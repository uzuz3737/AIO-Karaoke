"""Use uv for project environments, with pip available as a fallback."""

import os
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
import shutil
import subprocess
import venv

from . import local_tools
from .install_progress import report

UV_VERSION = "0.13.15"


@lru_cache(maxsize=4)
def _uv_command(root: Path) -> tuple[str, ...] | None:
    if executable := shutil.which("uv"):
        return (executable,)

    directory = root / "runtime/uv/.venv"
    python = directory / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if python.is_file() and (directory / ".ready").is_file():
        return (str(python), "-m", "uv")

    report("bootstrap")
    try:
        venv.create(directory, with_pip=find_spec("ensurepip") is not None)
        local_tools.seed_pip(root, python)
        subprocess.run(
            [python, "-m", "pip", "install", "--timeout", "60", f"uv=={UV_VERSION}"],
            check=True,
        )
        subprocess.run([python, "-m", "uv", "--version"], check=True, timeout=15)
        (directory / ".ready").touch()
        return (str(python), "-m", "uv")
    except (OSError, ValueError, subprocess.SubprocessError):
        print("uv is unavailable. Using pip for Python packages.", flush=True)
        return None


def install(root: Path, python: Path, *requirements, phase="python_packages"):
    if os.getenv("KARAOKE_PACKAGE_MANAGER", "uv").lower() != "pip":
        command = _uv_command(root)
        if command:
            report(phase, manager="uv")
            print(f"Installing Python packages with uv in {python.parent.parent}", flush=True)
            env = {**os.environ, "UV_CACHE_DIR": str(root / "runtime/cache/uv")}
            env.setdefault("UV_HTTP_TIMEOUT", "120")
            try:
                subprocess.run(
                    [*command, "pip", "install", "--python", python, "--link-mode", "copy", *requirements],
                    env=env, check=True,
                )
                return
            except (OSError, subprocess.CalledProcessError):
                print("uv could not install these packages. Retrying once with pip.", flush=True)
    report(phase, manager="pip")
    local_tools.seed_pip(root, python)
    subprocess.run(
        [python, "-m", "pip", "install", "--timeout", "120", *requirements], check=True,
    )
