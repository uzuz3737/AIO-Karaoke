"""Manage optional tools on the Karaoke host without modifying the core environment."""

import asyncio
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import sys
import tempfile
from threading import Lock
from time import monotonic

from .asr import asr_interpreter, managed_asr_python, mfa_command, qwen_interpreter
from .storage import ROOT_DIR, STORAGE_DIR
from .uvr import command as uvr_command, managed_interpreters
from .whisper_cuda import managed_cuda_supported

maintenance = Lock()
COMPONENTS = ("media", "uvr", "uvr-cuda", "asr", "asr-cuda", "qwen", "mfa")


def target():
    machine = platform.machine().lower()
    arch = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64"}.get(machine, machine)
    return f"{sys.platform}-{arch}"


def setup_marker() -> Path:
    return STORAGE_DIR / "setup.json"


def status_rows():
    build = target()
    media = ROOT_DIR / "runtime" / build / "media"
    suffix = ".exe" if os.name == "nt" else ""
    managed_media = all((media / (tool + suffix)).is_file() for tool in ("ffmpeg", "ffprobe"))
    ffmpeg_ready = all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe"))
    cpu, cuda = managed_interpreters()
    current = Path(uvr_command()[0])
    external_uvr = current not in (cpu, cuda) and shutil.which(str(current)) is not None
    lock = json.loads((ROOT_DIR / "scripts/tools.lock.json").read_text(encoding="utf8"))
    env = cpu.parents[1]
    cpu_available = cpu.is_file() and (
        any(env.glob("lib/python*/site-packages/uvr6-*.dist-info"))
        or any(env.glob("Lib/site-packages/uvr6-*.dist-info"))
    )
    gpu_available = cuda.is_file() and (cuda.parents[1] / ".ready").is_file()
    managed_asr = managed_asr_python()
    asr = asr_interpreter()
    asr_cuda = ROOT_DIR / "engines/asr-cuda"
    qwen = qwen_interpreter()
    aligner = mfa_command()
    mfa_managed = (ROOT_DIR / "engines/mfa").is_dir()
    python_supported = sys.version_info[:2] in {(3, 11), (3, 12)}
    return [
        dict(id="media", installed=ffmpeg_ready or managed_media,
             managed=managed_media or media.is_dir(),
             supported=build in lock, external=ffmpeg_ready and not managed_media, active=ffmpeg_ready),
        dict(id="uvr", installed=cpu_available, managed=cpu.parents[1].is_dir(),
             supported=not external_uvr, external=external_uvr, active=cpu_available and current == cpu),
        dict(id="uvr-cuda", installed=gpu_available, managed=cuda.parents[1].is_dir(),
             supported=not external_uvr and build in ("linux-x64", "win32-x64"),
             external=False, active=gpu_available and current == cuda),
        dict(id="asr", installed=asr is not None,
             managed=managed_asr.parents[1].is_dir(), supported=True,
             external=asr is not None and asr != str(managed_asr),
             active=asr is not None),
        dict(id="asr-cuda", installed=(asr_cuda / ".ready").is_file(), managed=asr_cuda.is_dir(),
             supported=managed_cuda_supported(), external=False, active=False),
        dict(id="qwen", installed=bool(qwen), managed=(ROOT_DIR / "engines/qwen/.venv").is_dir(),
             supported=python_supported, external=False, active=bool(qwen)),
        dict(id="mfa", installed=bool(aligner), managed=mfa_managed,
             supported=build in ("linux-x64", "linux-arm64", "darwin-x64", "darwin-arm64", "win32-x64"),
             external=False, active=bool(aligner)),
    ]


def enable_media_path():
    directory = str(ROOT_DIR / "runtime" / target() / "media")
    paths = os.environ.get("PATH", "").split(os.pathsep)
    if directory not in paths:
        os.environ["PATH"] = os.pathsep.join([directory, *paths])


class ComponentManager:
    def __init__(self):
        self.task: asyncio.Task | None = None
        self.operation: dict | None = None
        self.progress_file: Path | None = None
        self.started_at = 0.0

    @property
    def busy(self):
        return self.task is not None and not self.task.done()

    def status(self):
        operation = self.operation.copy() if self.operation else None
        if operation and operation["state"] == "running":
            operation["elapsed_seconds"] = int(monotonic() - self.started_at)
            if self.progress_file is not None:
                try:
                    operation["progress"] = json.loads(self.progress_file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    # A newly started installer may not have published a step yet.
                    pass
        return {
            "initialized": setup_marker().is_file(),
            "components": status_rows(),
            "operation": operation,
        }

    def launch(self, action: str, selection: list[str]):
        if self.busy or not maintenance.acquire(blocking=False):
            raise ValueError("Another component or model maintenance operation is active.")
        self.started_at = monotonic()
        self.progress_file = None
        self.operation = {
            "action": action, "selected": selection, "current": selection[0],
            "completed": [], "state": "running", "error": None,
        }
        self.task = asyncio.create_task(self._run(action, selection))

    async def _run(self, action: str, selection: list[str]):
        assert self.operation is not None
        operation = self.operation
        log = ROOT_DIR / "runtime/component-install.log"
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            with (
                tempfile.TemporaryDirectory(dir=log.parent, prefix="component-progress-") as directory,
                log.open("wb") as stream,
            ):
                for component in selection:
                    operation["current"] = component
                    self.progress_file = Path(directory) / f"{component}.json"
                    process = await asyncio.create_subprocess_exec(
                        sys.executable, "-m", "scripts.component_setup", action, component,
                        cwd=ROOT_DIR, stdin=asyncio.subprocess.DEVNULL,
                        stdout=stream, stderr=asyncio.subprocess.STDOUT,
                        env={**os.environ, "KARAOKE_COMPONENT_PROGRESS": str(self.progress_file)},
                        start_new_session=os.name != "nt",
                    )
                    try:
                        code = await asyncio.wait_for(process.wait(), timeout=3600)
                    except (asyncio.CancelledError, TimeoutError):
                        await self._terminate(process)
                        raise
                    if code:
                        raise OSError(f"{component} returned {code}")
                    if component == "media" and action == "install":
                        enable_media_path()
                    operation["completed"].append(component)
            operation["state"] = "completed"
        except asyncio.CancelledError:
            operation["state"] = "failed"
            operation["error"] = "The studio stopped during maintenance. Check component status before retrying."
            raise
        except (OSError, ValueError, TimeoutError):
            operation["state"] = "failed"
            operation["error"] = "Could not complete this operation. Check disk space and connectivity, then retry. Details are in runtime/component-install.log on the server."
        finally:
            operation["elapsed_seconds"] = int(monotonic() - self.started_at)
            self.progress_file = None
            maintenance.release()

    @staticmethod
    async def _terminate(process):
        if process.returncode is not None:
            return
        try:
            if os.name == "nt":
                kill = await asyncio.create_subprocess_exec(
                    "taskkill", "/PID", str(process.pid), "/T", "/F",
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                )
                if await kill.wait() != 0 and process.returncode is None:
                    process.terminate()
            else:
                os.killpg(process.pid, signal.SIGTERM)
            await asyncio.wait_for(process.wait(), timeout=5)
        except ProcessLookupError:
            pass
        except TimeoutError:
            if os.name != "nt":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
            await process.wait()

    async def stop(self):
        if self.busy:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
