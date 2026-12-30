"""Bridge the studio API to the project-managed UVR installation."""

import hashlib
import json
import os
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from threading import Lock

from .storage import ROOT_DIR
from .uvr import command

MANIFEST = json.loads((ROOT_DIR / "scripts/tools.lock.json").read_text("utf8"))["uvr6"]
MODELS = {"hq5": MANIFEST["model"], "hq4": MANIFEST["hq4"]}
FOLDER = ROOT_DIR / "models/uvr6"
lock = Lock()


def managed_python() -> Path:
    return ROOT_DIR / "engines/uvr6/.venv" / (
        "Scripts/python.exe" if os.name == "nt" else "bin/python"
    )


def managed() -> bool:
    python = managed_python()
    return (
        python.is_file()
        and Path(command()[0]) == python
        and Path(os.getenv("UVR_MODELS_DIR", FOLDER)).resolve() == FOLDER.resolve()
    )


def target(key: str) -> Path:
    return FOLDER / "MDX_Net_Models" / MODELS[key]["url"].rsplit("/", 1)[-1]


def pinned_models() -> list[dict]:
    items = []
    for key, model in MODELS.items():
        path = target(key)
        state = "missing"
        if path.is_file():
            with path.open("rb") as stream:
                valid = hashlib.file_digest(stream, "sha256").hexdigest() == model["sha256"]
            state = "verified" if valid else "checksum mismatch"
        name = f"UVR-MDX-NET Inst HQ {key[-1]}"
        items.append(dict(
            id=key, name=name, model_name=name if state == "verified" else None,
            state=state, architecture="MDX-Net", method="mdx", purpose="Instrumental",
            filename=path.name,
        ))
    return items


def upstream(key: str | None = None) -> dict:
    args = [str(managed_python()), str(ROOT_DIR / "scripts/uvr_catalog.py")]
    if key is not None:
        args.append(key)
    return json.loads(subprocess.check_output(args, timeout=3600 if key else 20))


def catalog(items: list[dict] | None = None) -> dict:
    local = managed()
    pinned = pinned_models()
    available = False
    if local:
        try:
            if items is None:
                items = upstream()["models"]
            available = True
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            items = []
    pinned_names = {model["filename"] for model in pinned}
    return {
        "managed": local,
        "full_catalog": available,
        "models": pinned + [model for model in items or [] if model["filename"] not in pinned_names],
    }


def install_catalog_model(key: str) -> dict:
    with lock:
        return upstream(key)


def install(key: str) -> None:
    with lock:
        path = target(key)
        if path.exists():
            raise FileExistsError
        path.parent.mkdir(parents=True, exist_ok=True)
        record = MODELS[key]
        digest = hashlib.sha256()
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            part = Path(tmp) / "model"
            with urllib.request.urlopen(record["url"], timeout=90) as response, part.open("wb") as out:
                while chunk := response.read(1024 * 1024):
                    if out.tell() + len(chunk) > 128 * 1024**2:
                        raise ValueError("Model exceeded size limit")
                    digest.update(chunk)
                    out.write(chunk)
            if digest.hexdigest() != record["sha256"]:
                raise ValueError("Model checksum mismatch")
            if path.exists():
                raise FileExistsError
            part.replace(path)
