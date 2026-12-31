"""Install and remove allowlisted project-local studio components."""

import argparse
from importlib.util import find_spec
import os
from pathlib import Path
import shutil
import tempfile
import venv

from . import local_tools, mfa_install, python_packages, uvr_install
from .install_progress import report

COMPONENTS = ("media", "uvr", "uvr-cuda", "asr", "asr-cuda", "qwen", "mfa")


def asr_python(root):
    name = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    return root / "engines/asr/.venv" / name


def component_folder(root, component):
    cpu, cuda = local_tools.managed_interpreters(root)
    return {
        "media": local_tools.tool_dirs(root)[1],
        "uvr": cpu.parents[1],
        "uvr-cuda": cuda.parents[1],
        "asr": asr_python(root).parents[1],
        "asr-cuda": root / "engines/asr-cuda",
        "qwen": root / "engines/qwen/.venv",
        "mfa": root / "engines/mfa",
    }[component]


def install_asr(root):
    install_python_component(root, asr_python(root), "asr")


def install_asr_cuda(root, folder):
    if local_tools.target() not in {"linux-x64", "win32-x64"}:
        raise ValueError("Whisper CUDA runtime is available on x64 Linux and Windows.")
    install_asr(root)
    if (folder / ".ready").is_file():
        return
    python = asr_python(root)
    # Existing installations can have a CTranslate2 build that still needs cuDNN.
    python_packages.install(root, python, "-r", root / "backend/requirements-asr.txt", phase="asr")
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".asr-cuda-") as work:
        staged = Path(work) / "runtime"
        python_packages.install(
            root, python, "--target", staged, "--only-binary=:all:",
            "nvidia-cuda-runtime-cu12>=12,<13", "nvidia-cublas-cu12>=12,<13", phase="asr_cuda",
        )
        (staged / ".ready").touch()
        if folder.is_dir():
            folder.rename(Path(work) / "old")
        staged.rename(folder)
    report("finalize")


def install_python_component(root, python, name):
    marker = python.parents[1] / ".ready"
    if marker.is_file() and python.is_file():
        return
    venv.create(python.parents[1], with_pip=find_spec("ensurepip") is not None)
    python_packages.install(root, python, "-r", root / f"backend/requirements-{name}.txt", phase=name)
    report("finalize")
    marker.touch()


def manage(root, action, component):
    folder = component_folder(root, component)
    if folder.is_symlink() or not folder.resolve().is_relative_to(root.resolve()):
        raise ValueError("Component directory is outside the project.")
    if action == "remove":
        report("remove")
        if folder.is_dir():
            # Move executables out of the search path before deleting the managed copy.
            with tempfile.TemporaryDirectory(prefix=".remove-", dir=folder.parent) as tmp:
                moved = Path(tmp) / folder.name
                folder.rename(moved)
                shutil.rmtree(moved)
        return
    if component == "media":
        local_tools.ensure_media(root, local=True)
    elif component == "asr":
        install_asr(root)
    elif component == "asr-cuda":
        install_asr_cuda(root, folder)
    elif component == "qwen":
        python = folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        install_python_component(root, python, "qwen")
    elif component == "mfa":
        mfa_install.install(root)
    else:
        uvr_install.ensure(root, gpu=component == "uvr-cuda", standard=component == "uvr")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "remove"))
    parser.add_argument("component", choices=COMPONENTS)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    local_tools.configure(root)
    manage(root, args.action, args.component)


if __name__ == "__main__":
    main()
