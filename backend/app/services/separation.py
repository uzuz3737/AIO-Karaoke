import asyncio
import io
import json
import os
import re
import sys
from collections.abc import Callable
from contextlib import redirect_stdout, suppress
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from .errors import CancellationRequested, SeparationError
from .storage import STORAGE_DIR, atomic_write_json

DEFAULT_MODEL = "melband-roformer-kim-vocals"
SETTINGS_PATH = STORAGE_DIR / "settings.json"
ProgressCallback = Callable[[dict[str, Any]], None]
_session: Any = None
_TOTAL_TIME_RE = re.compile(r"Estimated total processing time.*?:\s*([0-9]+(?:\.[0-9]+)?)\s*seconds", re.IGNORECASE)
_REMAINING_TIME_RE = re.compile(r"Estimated time remaining:\s*([0-9]+(?:\.[0-9]+)?)\s*seconds", re.IGNORECASE)


def _valid_model(value: object) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{2,100}", value) else None


def _valid_device(value: object) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(r"auto|cpu|cuda:\d+", value) else None


def load_settings() -> dict[str, str]:
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    model = _valid_model(data.get("model_name")) or _valid_model(os.getenv("MELBAND_MODEL")) or DEFAULT_MODEL
    device = _valid_device(data.get("device")) or _valid_device(os.getenv("MELBAND_DEVICE")) or "auto"
    return {"model_name": model, "device": device}


def save_settings(model_name: str, device: str) -> dict[str, str]:
    model = _valid_model(model_name)
    selected_device = _valid_device(device)
    if model is None or selected_device is None:
        raise ValueError("Invalid model name or device")
    settings = {"model_name": model, "device": selected_device}
    atomic_write_json(SETTINGS_PATH, settings)
    return settings


def _write_progress(path: Path | None, payload: dict[str, Any]) -> None:
    if path is None:
        return
    try:
        atomic_write_json(path, payload)
    except OSError:
        pass


def _estimate_total_chunks(input_folder: Path, config: Any) -> int | None:
    try:
        import soundfile as sf

        wav_files = sorted(input_folder.glob("*.wav"))
        if not wav_files:
            return None
        info = sf.info(str(wav_files[0]))
        total_samples = int(info.frames)
        inference_cfg = getattr(config, "inference", None)
        audio_cfg = getattr(config, "audio", None)
        if inference_cfg is not None and hasattr(inference_cfg, "chunk_size"):
            chunk_size = int(inference_cfg.chunk_size)
        elif audio_cfg is not None and hasattr(audio_cfg, "chunk_size"):
            chunk_size = int(audio_cfg.chunk_size)
        else:
            chunk_size = 588800
        num_overlap = int(getattr(inference_cfg, "num_overlap", 2))
        step = max(1, chunk_size // max(1, num_overlap))
        border = chunk_size - step
        if total_samples > 2 * border and border > 0:
            total_samples += 2 * border
        return max(1, (total_samples + step - 1) // step)
    except Exception:
        return None


class _InferenceProgressStream(io.TextIOBase):
    """Parse MelBand RoFormer's stdout ETA lines into structured progress updates."""

    def __init__(
        self,
        original: io.TextIOBase,
        progress_path: Path | None,
        total_chunks: int | None,
    ) -> None:
        self._original = original
        self._progress_path = progress_path
        self._total_chunks = total_chunks
        self._buffer = ""
        self._chunks_done = 0
        self._total_eta: float | None = None

    def write(self, data: str) -> int:
        if self._original is not None:
            try:
                self._original.write(data)
            except Exception:
                pass
        self._buffer += data
        while True:
            match = re.search(r"[\r\n]", self._buffer)
            if match is None:
                break
            line = self._buffer[: match.start()].strip()
            self._buffer = self._buffer[match.end() :]
            if line:
                self._handle_line(line)
        return len(data)

    def flush(self) -> None:
        if self._original is not None:
            try:
                self._original.flush()
            except Exception:
                pass

    def _handle_line(self, line: str) -> None:
        total_match = _TOTAL_TIME_RE.search(line)
        if total_match:
            total_eta = float(total_match.group(1))
            self._total_eta = total_eta
            self._chunks_done = 1
            remaining: float | None = None
            if self._total_chunks and self._total_chunks > 0:
                per_chunk = total_eta / self._total_chunks
                remaining = max(0.0, total_eta - per_chunk)
            self._emit(remaining)
            return

        remaining_match = _REMAINING_TIME_RE.search(line)
        if remaining_match:
            remaining = max(0.0, float(remaining_match.group(1)))
            if self._total_chunks is not None:
                self._chunks_done = min(self._total_chunks, self._chunks_done + 1)
            else:
                self._chunks_done += 1
            self._emit(remaining)

    def _emit(self, eta_seconds: float | None) -> None:
        percent: int | None = None
        if self._total_chunks and self._total_chunks > 0:
            percent = min(98, round((self._chunks_done / self._total_chunks) * 95))
        elif self._total_eta and self._total_eta > 0 and eta_seconds is not None:
            done_ratio = 1.0 - min(1.0, eta_seconds / self._total_eta)
            percent = min(98, max(0, round(done_ratio * 95)))

        _write_progress(
            self._progress_path,
            {
                "phase": "inferring",
                "percent": percent,
                "chunk": self._chunks_done,
                "total_chunks": self._total_chunks,
                "eta_seconds": round(eta_seconds, 1) if eta_seconds is not None else None,
            },
        )


def _separate_in_process(
    input_folder: str,
    store_dir: str,
    device: str,
    model_name: str,
    models_dir: str | None,
    progress_file: str | None = None,
) -> list[dict[str, str]]:
    global _session
    progress_path = Path(progress_file) if progress_file else None
    if _session is None:
        _write_progress(
            progress_path,
            {
                "phase": "loading_model",
                "percent": 0,
                "chunk": 0,
                "total_chunks": None,
                "eta_seconds": None,
            },
        )
        try:
            from mel_band_roformer import MelBandRoformerSession
        except ImportError as exc:
            raise SeparationError(
                "MelBand RoFormer is not installed; install backend/requirements-ml.txt"
            ) from exc
        options: dict[str, Any] = {
            "model_name": model_name,
            "device": device,
            "progress": False,
        }
        if models_dir:
            options["models_dir"] = models_dir
        _session = MelBandRoformerSession(**options).load()

    total_chunks = _estimate_total_chunks(Path(input_folder), getattr(_session, "_config", None))
    _write_progress(
        progress_path,
        {
            "phase": "inferring",
            "percent": 2,
            "chunk": 0,
            "total_chunks": total_chunks,
            "eta_seconds": None,
        },
    )

    stream = _InferenceProgressStream(sys.stdout, progress_path, total_chunks)
    with redirect_stdout(stream):
        manifest = _session.infer(input_folder, store_dir=store_dir, output_format="wav_float32")

    _write_progress(
        progress_path,
        {
            "phase": "writing_stems",
            "percent": 98,
            "chunk": total_chunks,
            "total_chunks": total_chunks,
            "eta_seconds": 0.0,
        },
    )
    return manifest


def _close_in_process() -> None:
    global _session
    if _session is not None:
        _session.close()
        _session = None


async def _poll_progress_file(
    progress_path: Path, callback: ProgressCallback
) -> None:
    last_payload: dict[str, Any] | None = None
    while True:
        try:
            if progress_path.is_file():
                payload = json.loads(progress_path.read_text(encoding="utf-8"))
                if isinstance(payload, dict) and payload != last_payload:
                    last_payload = payload
                    callback(payload)
        except (OSError, json.JSONDecodeError):
            pass
        await asyncio.sleep(0.35)


class SeparationService:
    def __init__(self) -> None:
        self._executor: ProcessPoolExecutor | None = None
        self._abort_requested = False
        # shortcut: saved model/device changes apply on the next backend start, not to a live session
        settings = load_settings()
        self.model_name = settings["model_name"]
        self.device = settings["device"]
        self.models_dir = os.getenv("MELBAND_MODELS_DIR") or None

    @property
    def model_version(self) -> str:
        try:
            return version("melband-roformer-infer")
        except PackageNotFoundError:
            return "not-installed"

    async def separate(
        self,
        input_folder: Path,
        store_dir: Path,
        on_progress: ProgressCallback | None = None,
    ) -> list[dict[str, str]]:
        self._abort_requested = False
        if self._executor is None:
            self._executor = ProcessPoolExecutor(max_workers=1)
        progress_path = store_dir / ".separation-progress.json"
        poller: asyncio.Task[None] | None = None
        if on_progress is not None:
            poller = asyncio.create_task(_poll_progress_file(progress_path, on_progress))
        try:
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(
                self._executor,
                _separate_in_process,
                str(input_folder),
                str(store_dir),
                self.device,
                self.model_name,
                self.models_dir,
                str(progress_path),
            )
        except asyncio.CancelledError:
            await self.cancel_active()
            raise
        except BrokenProcessPool as exc:
            await self._discard_executor()
            if self._abort_requested:
                raise CancellationRequested("Cancelled by user") from exc
            raise SeparationError("Vocal separation worker exited unexpectedly") from exc
        except Exception as exc:
            if self._abort_requested:
                await self._discard_executor()
                raise CancellationRequested("Cancelled by user") from exc
            await self._discard_executor()
            message = str(exc)
            if "out of memory" in message.lower():
                raise SeparationError(
                    "CUDA ran out of memory during separation; retry with MELBAND_DEVICE=cpu"
                ) from exc
            if isinstance(exc, SeparationError):
                raise
            raise SeparationError(f"Vocal separation failed: {message}") from exc
        finally:
            if poller is not None:
                poller.cancel()
                with suppress(asyncio.CancelledError):
                    await poller
            with suppress(OSError):
                progress_path.unlink(missing_ok=True)

    async def cancel_active(self) -> None:
        self._abort_requested = True
        executor, self._executor = self._executor, None
        if executor is not None:
            await asyncio.to_thread(_terminate_executor, executor)

    async def _discard_executor(self) -> None:
        executor, self._executor = self._executor, None
        if executor is not None:
            await asyncio.to_thread(_terminate_executor, executor)

    async def close(self) -> None:
        executor = self._executor
        if executor is None:
            return
        self._executor = None
        try:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(executor, _close_in_process)
        except Exception:
            pass
        await asyncio.to_thread(executor.shutdown, wait=True, cancel_futures=True)


def _terminate_executor(executor: ProcessPoolExecutor) -> None:
    processes = getattr(executor, "_processes", None) or {}
    for proc in list(processes.values()):
        with suppress(Exception):
            proc.terminate()
    for proc in list(processes.values()):
        with suppress(Exception):
            proc.join(timeout=3)
            if proc.is_alive():
                proc.kill()
                proc.join(timeout=1)
    with suppress(Exception):
        executor.shutdown(wait=False, cancel_futures=True)
