"""Project-local tools for the launcher. Requires only the Python standard library."""

import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile

from .install_progress import report

LOCK = json.loads(Path(__file__).with_name("tools.lock.json").read_text(encoding="utf-8"))
WINDOWS = os.name == "nt"
NPM = "npm.cmd" if WINDOWS else "npm"


def target():
    machine = platform.machine().lower()
    arch = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64"}.get(machine, machine)
    return f"{sys.platform}-{arch}"


def tool_dirs(root):
    base = root / "runtime" / target()
    node = base / "node"
    return (node if WINDOWS else node / "bin", base / "media")


def configure(root):
    """Only affect this launcher and its children. Never modify the shell profile."""
    node, media = tool_dirs(root)
    bins = [node, media, root / "runtime/bin"]
    os.environ["PATH"] = os.pathsep.join([*(str(p) for p in bins), os.environ.get("PATH", "")])
    cache = root / "runtime/cache"
    os.environ.update(PIP_CACHE_DIR=str(cache / "pip"), npm_config_cache=str(cache / "npm"))
    for key, path in {
        "XDG_CACHE_HOME": cache,
        "TORCH_HOME": cache / "torch",
        "HF_HOME": cache / "huggingface",
        "MELBAND_MODELS_DIR": root / "models/melband",
    }.items():
        os.environ.setdefault(key, str(path))
    configure_uvr(root)


def managed_python(root, *, cuda=None):
    folder = root / "engines/uvr6"
    executable = "Scripts/python.exe" if WINDOWS else "bin/python"
    gpu = folder / ".venv-cuda"
    if cuda is None:
        cuda = (gpu / ".ready").is_file() and (gpu / executable).is_file()
    return (gpu if cuda else folder / ".venv") / executable


def managed_interpreters(root):
    return (managed_python(root, cuda=False), managed_python(root, cuda=True))


def configure_uvr(root):
    """Explicit overrides and a bundled CLI take priority over a managed interpreter."""
    python = managed_python(root)
    bundled = root / "engines/uvr6" / ("UVR_CLI.exe" if os.name == "nt" else "UVR_CLI")
    if os.getenv("UVR_PYTHON") or os.getenv("UVR_CLI"):
        if os.getenv("UVR_PYTHON") not in [str(path) for path in managed_interpreters(root)]:
            return
    elif bundled.is_file():
        os.environ["UVR_CLI"] = str(bundled)
    elif python.is_file():
        os.environ["UVR_PYTHON"] = str(python)
        os.environ["KARAOKE_AUTO_UVR_PYTHON"] = str(python)
    else:
        return
    os.environ.setdefault("UVR_MODELS_DIR", str(root / "models/uvr6"))
    os.environ.setdefault("UVR_USER_DATA_DIR", str(root / "runtime/uvr6"))


def fetch(record, directory):
    url = record["url"]
    path = directory / url.rsplit("/", 1)[-1]
    print("Downloading", path.name, flush=True)
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=90) as response, path.open("wb") as out:
        length = getattr(response, "headers", {}).get("Content-Length", "")
        total = int(length) if length.isdecimal() and int(length) > 0 else None
        received = 0
        updated = 0.0
        report("download", asset=path.name, downloaded=received, total=total)
        while chunk := response.read(1024 * 1024):
            digest.update(chunk)
            out.write(chunk)
            received += len(chunk)
            now = time.monotonic()
            if now - updated >= 0.35:
                report("download", asset=path.name, downloaded=received, total=total)
                updated = now
    report("verify", asset=path.name, downloaded=received, total=total)
    if digest.hexdigest() != record["sha256"]:
        raise ValueError(f"Checksum mismatch for {path.name}. Download discarded.")
    return path


def extract_node(archive, work):
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(work)
    else:
        if not hasattr(tarfile, "data_filter"):
            raise ValueError("Update Python to 3.11.4+ to unpack the Node.js archive safely.")
        with tarfile.open(archive) as tar:
            tar.extractall(work, filter="data")
    return work / archive.name.split(".tar.gz")[0].removesuffix(".zip")


def extract_media(archive, tool, folder):
    filename = tool + (".exe" if WINDOWS else "")
    with tarfile.open(archive) as tar:
        for name, dest in [(f"bin/{filename}", filename), ("LICENSE", tool + "-LICENSE")]:
            member = tar.getmember("package/" + name)
            if not member.isfile():
                raise ValueError(f"Unexpected archive entry {name}")
            with tar.extractfile(member) as src, (folder / dest).open("wb") as out:
                shutil.copyfileobj(src, out)
    (folder / filename).chmod(0o755)


def probe(executable, flag):
    if not executable:
        return ""
    try:
        result = subprocess.run([executable, flag], capture_output=True, timeout=15, check=True)
        return result.stdout.decode(errors="replace").strip().splitlines()[0]
    except (IndexError, OSError, subprocess.SubprocessError):
        return ""


def check(names, directory=None):
    paths = {}
    for tool in names:
        name = NPM if tool == "npm" else tool
        path = shutil.which(name, path=str(directory)) if directory else shutil.which(name)
        version = probe(path, "-version" if tool.startswith("ff") else "--version")
        if tool == "node":
            major = version.lstrip("v").split(".")[0]
            if not major.isdigit() or int(major) < 22:
                version = ""
        paths[tool] = path if version else None
    return paths


def install_group(root, names, destination):
    spec = LOCK.get(target())
    if not spec:
        raise ValueError(
            f"No automatic build for {target()}. Place {', '.join(names)} in runtime/bin."
        )
    base = destination.parent
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        work = Path(tmp)
        if "node" in names:
            staged = extract_node(fetch(spec["node"], work), work)
            bins = staged if WINDOWS else staged / "bin"
        else:
            bins = staged = work / "media"
            staged.mkdir()
            for name in names:
                archive = fetch(spec[name], work)
                report("extract", asset=archive.name)
                extract_media(archive, name, staged)
        report("check")
        original = os.environ["PATH"]
        try:
            os.environ["PATH"] = str(bins) + os.pathsep + original
            if not all(check(names, bins).values()):
                raise ValueError(
                    f"Downloaded {', '.join(names)} failed the version check on {target()}."
                )
        finally:
            os.environ["PATH"] = original
        # Do not replace a working installation until the entire group passes.
        previous = work / "previous"
        if destination.exists():
            destination.rename(previous)
        try:
            staged.rename(destination)
        except OSError:
            if previous.exists():
                previous.rename(destination)
            raise


def ensure_media(root, local=False):
    media = tool_dirs(root)[1]
    names = ("ffmpeg", "ffprobe")
    if not all(check(names, media if local else None).values()):
        print("Installing project copies of FFmpeg and FFprobe", flush=True)
        install_group(root, names, media)


def ensure_node(root, local=False):
    node = tool_dirs(root)[0]
    names = ("node", "npm")
    if not all(check(names, node if local else None).values()):
        print("Installing project copies of Node.js and npm", flush=True)
        install_group(root, names, node if WINDOWS else node.parent)
    return shutil.which(NPM)


def ensure_tools(root, local=False):
    npm = ensure_node(root, local=local)
    ensure_media(root, local=local)
    return npm


def seed_pip(root, python):
    """Support minimal Python installs where venv exists but ensurepip is absent."""
    if subprocess.run([python, "-m", "pip", "--version"], capture_output=True).returncode == 0:
        return
    temp = root / "runtime"
    temp.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temp) as tmp:
        wheel = fetch(LOCK["pip"], Path(tmp))
        subprocess.run(
            [python, "-m", "pip", "install", "--no-index", "--no-deps", str(wheel)],
            env={**os.environ, "PYTHONPATH": str(wheel)},
            check=True,
        )
