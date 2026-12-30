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


def install_package(root, python):
    env = python.parents[1]
    venv.create(env, with_pip=find_spec("ensurepip") is not None)
    local_tools.seed_pip(root, python)
    pip = [str(python), "-m", "pip", "install", "--timeout", "120"]
    # Match torch, torchaudio and torchvision. Avoid the large NVIDIA wheels on CPU hosts.
    suffix = "" if sys.platform == "darwin" else "+cpu"
    index = ["--extra-index-url", "https://download.pytorch.org/whl/cpu"] if suffix else []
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
        subprocess.run([*pip, str(archive), "onnxruntime>=1.17"], check=True)


def ensure(root):
    local_tools.configure_uvr(root)
    python = local_tools.managed_python(root)
    external = os.getenv("UVR_PYTHON") != str(python) and (
        os.getenv("UVR_PYTHON") or os.getenv("UVR_CLI") or shutil.which("UVR_CLI")
    )
    if not external:
        if (
            not python.is_file()
            or subprocess.run(
                [python, "-m", "uvr6.cli", "--version"], capture_output=True, timeout=60
            ).returncode
        ):
            print(
                "Installing UVR 6 in engines/uvr6. The first install can take several minutes.",
                flush=True,
            )
            install_package(root, python)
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
    print(f"UVR 6 ready with {MODEL}.")
