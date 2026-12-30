"""UVR 6 two-stem CLI adapter. Never run a user-supplied shell command."""

import asyncio
import os
from pathlib import Path
import shutil
import tempfile

from .errors import CancellationRequested, SeparationError
from .storage import ROOT_DIR


def command() -> list[str]:
    if interpreter := os.environ.get("UVR_PYTHON"):
        if Path(interpreter).is_relative_to(ROOT_DIR / "engines/uvr6/.venv"):
            return [interpreter, str(ROOT_DIR / "scripts/uvr_cli.py")]
        return [interpreter, "-m", "uvr6.cli"]
    if binary := os.environ.get("UVR_CLI"):
        return [binary]
    bundled = ROOT_DIR / "engines/uvr6" / ("UVR_CLI.exe" if os.name == "nt" else "UVR_CLI")
    if bundled.is_file():
        return [str(bundled)]
    python = ROOT_DIR / "engines/uvr6/.venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if python.is_file():
        return [str(python), str(ROOT_DIR / "scripts/uvr_cli.py")]
    return [shutil.which("UVR_CLI") or "UVR_CLI"]


class UVR:
    def __init__(self):
        self.process = None
        self.cancelled = False

    async def cancel(self):
        self.cancelled = True
        process = self.process
        if process and process.returncode is None:
            try:
                process.terminate()
                await asyncio.wait_for(process.wait(), 5)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
            except ProcessLookupError:
                pass

    async def separate(self, source: Path, output: Path, model, device, method, progress):
        self.cancelled = False
        args = [
            *command(),
            "separate",
            "--method",
            method,
            "--model",
            model,
            "--defaults",
            "--format",
            "WAV",
            "--output",
            str(output),
        ]
        if method == "demucs":
            args.extend(("--set", "demucs_stems=Vocals"))
        if device == "cpu":
            args.append("--cpu")
        if progress:
            progress({"phase": "inferring", "percent": None})
        with tempfile.TemporaryFile() as log:
            try:
                self.process = await asyncio.create_subprocess_exec(
                    *args,
                    str(source),
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=log,
                    stderr=asyncio.subprocess.STDOUT,
                )
                if self.cancelled:
                    await self.cancel()
                code = await self.process.wait()
            except asyncio.CancelledError:
                await self.cancel()
                raise
            except OSError as exc:
                raise SeparationError(
                    "Could not start UVR 6. Run karaoke.py install or check UVR_CLI and UVR_PYTHON."
                ) from exc
            finally:
                self.process = None
            if self.cancelled:
                raise CancellationRequested("Cancelled by user")
            if code:
                log.seek(max(0, log.tell() - 500))
                raise SeparationError(
                    f"UVR exited with {code}. " + log.read().decode(errors="replace")
                )
        manifest = []
        for stem in ("vocals", "instrumental"):
            matches = [
                p
                for p in output.rglob("*")
                if p.name.lower().endswith(f"({stem}).wav")
                and p.is_file()
                and p.resolve().is_relative_to(output.resolve())
            ]
            if len(matches) != 1:
                raise SeparationError(f"Expected one {stem} WAV from UVR. Select a two-stem model.")
            manifest.append({"output_id": stem, "output_path": str(matches[0])})
        return manifest
