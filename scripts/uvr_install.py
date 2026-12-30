"""Install the upstream UVR 6 CLI and a two-stem MDX model locally."""

import hashlib
from importlib.util import find_spec
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import venv

from . import local_tools

SPEC = local_tools.LOCK["uvr6"]
MODEL = "UVR-MDX-NET Inst HQ 5"


def command():
    if python := os.getenv("UVR_PYTHON"):
        return [python, "-m", "uvr6.cli"]
    return [os.getenv("UVR_CLI") or "UVR_CLI"]


def ensure_model(folder):
    folder.mkdir(parents=True, exist_ok=True)
    model = SPEC["model"]
    path = folder / model["url"].rsplit("/", 1)[-1]
    if path.is_file():
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() == model["sha256"]:
                return
        raise ValueError(f"Unexpected model checksum. Move {path} aside before retrying.")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        local_tools.fetch(model, Path(tmp)).replace(path)


def install_package(root, python, *, cuda=False):
    env = python.parents[1]
    venv.create(env, with_pip=find_spec("ensurepip") is not None)
    local_tools.seed_pip(root, python)
    pip = [str(python), "-m", "pip", "install", "--timeout", "120"]
    # Match torch, torchaudio and torchvision. Avoid the large NVIDIA wheels on CPU hosts.
    flavor = "cu128" if cuda else ("cpu" if sys.platform != "darwin" else None)
    suffix = f"+{flavor}" if flavor else ""
    index = ["--index-url", f"https://download.pytorch.org/whl/{flavor}"] if flavor else []
    runtime = "onnxruntime-gpu>=1.21,<1.27" if cuda else "onnxruntime>=1.17"
    with tempfile.TemporaryDirectory(dir=env.parent) as tmp:
        archive = Path(tmp) / "uvr6.zip"
        local_tools.fetch(SPEC["source"], Path(tmp)).rename(archive)
        subprocess.run(
            [
                *pip,
                *index,
                f"torch==2.11.0{suffix}",
                f"torchaudio==2.11.0{suffix}",
                f"torchvision==0.26.0{suffix}",
            ],
            check=True,
        )
        subprocess.run([*pip, str(archive), runtime], check=True)


def gpu_target_supported():
    return local_tools.target() in ("linux-x64", "win32-x64")


def cli_installed(python):
    return python.is_file() and subprocess.run(
        [python, "-m", "uvr6.cli", "--version"], capture_output=True, timeout=60,
    ).returncode == 0


def ensure(root, *, gpu=False, standard=False):
    local_tools.configure_uvr(root)
    active = os.getenv("UVR_PYTHON")
    external = (
        active and active not in [str(path) for path in local_tools.managed_interpreters(root)]
    ) or (not active and (os.getenv("UVR_CLI") or shutil.which("UVR_CLI")))
    if (gpu or standard) and external:
        raise ValueError("An external UVR is configured. Use its GPU setup or clear the UVR override.")
    if gpu and not gpu_target_supported():
        raise ValueError("--uvr-gpu needs 64-bit x86 Linux or Windows with an NVIDIA GPU.")

    if not external:
        cpu, cuda = local_tools.managed_interpreters(root)
        if gpu:
            python = cuda
        elif standard:
            python = cpu
        else:
            python = Path(active) if active else local_tools.managed_python(root)
        is_cuda = python == cuda
        ready = python.parents[1] / ".ready" if is_cuda else None
        if not cli_installed(python) or (ready is not None and not ready.is_file()):
            build = "NVIDIA CUDA" if is_cuda else "standard"
            print(f"Installing UVR 6 ({build}) in {python.parents[1]}.", flush=True)
            if ready is not None:
                ready.unlink(missing_ok=True)
                install_package(root, python, cuda=True)
            else:
                install_package(root, python)
        if not active or active == os.getenv("KARAOKE_AUTO_UVR_PYTHON") or gpu or standard:
            os.environ["KARAOKE_AUTO_UVR_PYTHON"] = str(python)
        os.environ["UVR_PYTHON"] = str(python)
        local_tools.configure_uvr(root)
        ensure_model(Path(os.environ["UVR_MODELS_DIR"]) / "MDX_Net_Models")
    result = subprocess.run([*command(), "list-models"], capture_output=True, timeout=120)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace")[-500:] or "UVR list-models failed")
    models = [
        line.strip().split("  [", 1)[0]
        for line in result.stdout.decode(errors="replace").splitlines()
        if "[needs setup]" not in line
    ]
    if MODEL not in models:
        if external:
            print(f"External UVR has no {MODEL}. Choose an installed two-stem model in Settings.")
            return
        raise ValueError(f"UVR did not recognize {MODEL}.")
    if not external and ready is not None:
        ready.touch()
    print(f"UVR 6 ready with {MODEL}.")


def device_info():
    uvr = command()
    if not shutil.which(uvr[0]):
        return "unavailable"
    try:
        result = subprocess.run([*uvr, "devices"], capture_output=True, timeout=15, check=True)
    except (OSError, subprocess.SubprocessError):
        return "device probe unavailable"
    return next(iter(result.stdout.decode(errors="replace").splitlines()), "device probe unavailable")
