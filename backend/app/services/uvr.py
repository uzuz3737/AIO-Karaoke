"""UVR 6 two-stem CLI adapter. Never run a user-supplied shell command."""

import asyncio
import os
from functools import lru_cache
from pathlib import Path
import shutil
import subprocess
import tempfile

from .errors import CancellationRequested, SeparationError
from .storage import ROOT_DIR


def managed_interpreters() -> tuple[Path, Path]:
    folder = ROOT_DIR / "engines/uvr6"
    executable = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    return folder / ".venv" / executable, folder / ".venv-cuda" / executable


def command() -> list[str]:
    cpu, cuda = managed_interpreters()
    wrapper = str(ROOT_DIR / "scripts/uvr_cli.py")
    interpreter = os.environ.get("UVR_PYTHON")
    if interpreter and interpreter != os.environ.get("KARAOKE_AUTO_UVR_PYTHON"):
        if Path(interpreter) in (cpu, cuda):
            return [interpreter, wrapper]
        return [interpreter, "-m", "uvr6.cli"]
    if binary := os.environ.get("UVR_CLI"):
        return [binary]
    bundled = ROOT_DIR / "engines/uvr6" / ("UVR_CLI.exe" if os.name == "nt" else "UVR_CLI")
    if bundled.is_file():
        return [str(bundled)]
    if cuda.is_file() and (cuda.parents[1] / ".ready").is_file():
        return [str(cuda), wrapper]
    if cpu.is_file():
        return [str(cpu), wrapper]
    return [shutil.which("UVR_CLI") or "UVR_CLI"]


def device_info() -> str:
    cli = command()
    if not shutil.which(cli[0]):
        return "UVR 6 missing"
    # This is UVR's startup-time device detection, not a measurement of an active job.
    # Use the lightweight module entry point for the managed environment.
    if Path(cli[0]) in managed_interpreters():
        cli = [cli[0], "-m", "uvr6.cli"]
    return _device_info(tuple(cli))


@lru_cache(maxsize=4)
def _device_info(cli: tuple[str, ...]) -> str:
    try:
        output = subprocess.check_output([*cli, "devices"], timeout=15, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return "Device probe unavailable"
    return next(iter(output.decode(errors="replace").splitlines()), "Device probe unavailable")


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
                    "Could not start UVR 6. Install it in Settings → Components or check the external UVR configuration."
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
