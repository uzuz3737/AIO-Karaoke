import asyncio
import json
from importlib.util import find_spec
import os
import sys
import tempfile
from pathlib import Path

from .errors import CancellationRequested, PipelineError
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


class Transcriber:
    def __init__(self) -> None:
        self.process: asyncio.subprocess.Process | None = None

    async def cancel(self) -> None:
        process = self.process
        if process is None or process.returncode is not None:
            return
        try:
            process.terminate()
            await asyncio.wait_for(process.wait(), 5)
        except TimeoutError:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()
        except ProcessLookupError:
            pass

    async def run(self, source: Path, language, progress, should_cancel) -> LyricsTrack:
        python = asr_interpreter()
        if not python:
            raise PipelineError("Install the transcription engine in Settings → Components.")
        cache = Path(os.getenv("KARAOKE_ASR_MODELS_DIR", ROOT_DIR / "models/asr")).resolve()
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="karaoke-asr-") as folder:
            output = Path(folder) / "subtitles.json"
            with tempfile.TemporaryFile() as log:
                try:
                    self.process = await asyncio.create_subprocess_exec(
                        python, str(ROOT_DIR / "backend/app/workers/asr_runner.py"),
                        str(source), str(output), str(cache), language or "",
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
                        log.seek(max(0, log.tell() - 900))
                        error = log.read().decode(errors="replace").strip().splitlines()
                        raise PipelineError(f"ASR failed. {error[-1] if error else 'Check the model cache and ASR installation.'}")
                    data = json.loads(output.read_text(encoding="utf-8"))
                    if not data.get("cues"):
                        raise PipelineError("No intelligible lyrics were detected in the vocal stem.")
                    return LyricsTrack(provider="faster-whisper", **data)
                except TimeoutError as exc:
                    raise PipelineError("ASR did not finish within 30 minutes.") from exc
                finally:
                    await self.cancel()
                    self.process = None
