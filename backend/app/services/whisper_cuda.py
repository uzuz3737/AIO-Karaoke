"""Locate project-managed CUDA libraries for the isolated Whisper process."""

import os
from pathlib import Path
import platform
import sys


def managed_cuda_supported() -> bool:
    return sys.platform in {"linux", "win32"} and platform.machine().lower() in {"amd64", "x86_64"}


def cuda_library_dirs(root: Path, python: str, *, windows: bool) -> list[str]:
    runtime = root / "engines/asr-cuda"
    uvr = root / "engines/uvr6/.venv-cuda"
    sites = [runtime] if (runtime / ".ready").is_file() else []
    gpu_venvs = [uvr] if (uvr / ".ready").is_file() else []
    interpreter = Path(python).absolute()
    # A virtual environment's package paths are based on the launcher path, not
    # on the target of its Python symlink.
    gpu_venvs.append(interpreter.parent.parent)
    for venv in gpu_venvs:
        if windows:
            sites.append(venv / "Lib/site-packages")
        else:
            sites.extend(sorted(venv.glob("lib/python*/site-packages")))
    dirs = []
    for site in sites:
        for package in sorted((site / "nvidia").glob("*")):
            dirs.extend(package / name for name in (("bin", "lib") if windows else ("lib",)))
        dirs.append(site / "torch/lib")
    return list(dict.fromkeys(str(path) for path in dirs if path.is_dir()))


def whisper_environment(root: Path, python: str, env: dict[str, str]) -> dict[str, str]:
    if env.get("KARAOKE_WHISPER_DEVICE", "").lower() == "cpu" or sys.platform not in {"linux", "win32", "darwin"}:
        return {**env, "KARAOKE_WHISPER_DEVICE": "cpu"}
    if sys.platform == "darwin":
        return env
    windows = sys.platform == "win32"
    dirs = cuda_library_dirs(root, python, windows=windows)
    if windows and env.get("CUDA_PATH"):
        path = Path(env["CUDA_PATH"]) / "bin"
        if path.is_dir():
            dirs.append(str(path))
    if not dirs:
        return env
    variable = "PATH" if windows else "LD_LIBRARY_PATH"
    existing = env.get(variable)
    paths = dirs + ([existing] if existing else [])
    configured = {**env, variable: os.pathsep.join(paths)}
    if windows:
        configured["KARAOKE_CUDA_LIBRARY_DIRS"] = os.pathsep.join(dirs)
    return configured
