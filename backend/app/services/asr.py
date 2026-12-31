import asyncio
import json
from importlib.util import find_spec
import os
import signal
import sys
import tempfile
from pathlib import Path

from .alignment_models import PRESETS, ensure_model
from .errors import CancellationRequested, PipelineError
from .lyric_alignment import aligned_track
from .lyrics import LyricsTrack
from .storage import ROOT_DIR

ASR_NAME = "faster-whisper small"


def managed_asr_python() -> Path:
    name = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    return ROOT_DIR / "engines/asr/.venv" / name


def asr_interpreter() -> str | None:
    python = managed_asr_python()
    if python.is_file() and (python.parents[1] / ".ready").is_file():
        return str(python)
    return sys.executable if find_spec("faster_whisper") is not None else None


def qwen_interpreter() -> str | None:
    suffix = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    folder = ROOT_DIR / "engines/qwen/.venv"
    python = folder / suffix
    return str(python) if python.is_file() and (folder / ".ready").is_file() else None


def mfa_command() -> list[str] | None:
    folder = ROOT_DIR / "engines/mfa"
    executable = folder / ("micromamba.exe" if os.name == "nt" else "micromamba")
    if executable.is_file() and (folder / ".ready").is_file() and (folder / "environment/conda-meta/history").is_file():
        return [str(executable), "--root-prefix", str(ROOT_DIR / "runtime/cache/mamba"),
                "run", "--prefix", str(folder / "environment"), "python"]
    return None


class Transcriber:
    def __init__(self) -> None:
        self.process: asyncio.subprocess.Process | None = None

    async def cancel(self) -> None:
        process = self.process
        if process is None or process.returncode is not None:
            return
        try:
            if os.name == "nt":
                process.terminate()
            else:
                os.killpg(process.pid, signal.SIGTERM)
            await asyncio.wait_for(process.wait(), 5)
        except TimeoutError:
            try:
                if os.name == "nt":
                    process.kill()
                else:
                    os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await process.wait()
        except ProcessLookupError:
            pass

    async def run(
        self, source: Path, language, progress, should_cancel, *, engine="whisper", text=None,
        alignment_model=None,
    ) -> LyricsTrack:
        aligner = mfa_command() if engine == "mfa" else None
        if engine == "mfa" and not aligner:
            raise PipelineError("Install local lyric alignment in Settings → Components.")
        with tempfile.TemporaryDirectory(prefix="karaoke-asr-") as folder:
            output = Path(folder) / "subtitles.json"
            env = {**os.environ}
            if aligner:
                env["MFA_ROOT_DIR"] = str(ROOT_DIR / "models/mfa")
                env["PYTHONUTF8"] = "1"
                env["PYTHONIOENCODING"] = "utf-8"
                env["NO_COLOR"] = "1"
            env.pop("KARAOKE_AUDIOSHAKE_API_KEY", None)
            env.pop("KARAOKE_MUSIXMATCH_API_KEY", None)
            if aligner:
                key = alignment_model or "thai_mfa"
                if key not in PRESETS:
                    raise PipelineError("The selected local alignment model is unavailable.")
                language = PRESETS[key].language
                progress(3, "preparing_alignment_model")
                acoustic, dictionary = await ensure_model(key, ROOT_DIR / "models/mfa", should_cancel)
                if should_cancel():
                    raise CancellationRequested("Alignment cancelled")
                progress(8, "aligning_lyrics")
                transcript = Path(folder) / "lyrics.lab"
                transcript.write_text(text, encoding="utf-8")
                args = [*aligner, str(ROOT_DIR / "backend/app/workers/mfa_runner.py"),
                        str(source), str(transcript), str(output), language, str(acoustic), str(dictionary)]
            else:
                python = qwen_interpreter() if engine == "qwen" else asr_interpreter()
                if not python:
                    raise PipelineError("Install the transcription engine in Settings → Components.")
                cache = Path(os.getenv("KARAOKE_ASR_MODELS_DIR", ROOT_DIR / "models/asr")).resolve()
                cache.mkdir(parents=True, exist_ok=True)
                worker = "qwen_runner.py" if engine == "qwen" else "asr_runner.py"
                args = [python, str(ROOT_DIR / "backend/app/workers" / worker),
                        str(source), str(output), str(cache), language or ""]
                if engine == "whisper-large":
                    args.append("large-v3")
            with tempfile.TemporaryFile() as log:
                try:
                    self.process = await asyncio.create_subprocess_exec(
                        *args, env=env, start_new_session=os.name != "nt",
                        stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=log,
                    )
                    async with asyncio.timeout(1800):
                        assert self.process.stdout is not None
                        async for line in self.process.stdout:
                            if should_cancel():
                                raise CancellationRequested("Transcription cancelled")
                            value = line.strip()
                            if value.isdigit():
                                progress(min(95, max(5, int(value))))
                        code = await self.process.wait()
                    if should_cancel():
                        raise CancellationRequested("Transcription cancelled")
                    if code:
                        end = log.seek(0, os.SEEK_END)
                        log.seek(max(0, end - 4096))
                        error = log.read().decode(errors="replace").strip()
                        if aligner:
                            details = error or f"Montreal Forced Aligner exited with code {code}."
                            raise PipelineError(f"Lyric alignment failed ({PRESETS[key].label}). {details}")
                        last_line = error.splitlines()[-1] if error else "Check the model cache and ASR installation."
                        raise PipelineError(f"ASR failed. {last_line}")
                    data = json.loads(output.read_text(encoding="utf-8"))
                    if aligner:
                        return aligned_track(text, data, language, key)
                    if not data.get("cues"):
                        raise PipelineError("No intelligible lyrics were detected in the vocal stem.")
                    return LyricsTrack(provider="qwen" if engine == "qwen" else "faster-whisper", **data)
                except TimeoutError as exc:
                    task = "Lyric alignment" if aligner else "ASR"
                    raise PipelineError(f"{task} did not finish within 30 minutes.") from exc
                finally:
                    await self.cancel()
                    self.process = None
