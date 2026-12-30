"""The studio only manages pinned MDX files in the project's UVR installation."""

import hashlib
import json
import os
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


def managed() -> bool:
    python = ROOT_DIR / "engines/uvr6/.venv" / (
        "Scripts/python.exe" if os.name == "nt" else "bin/python"
    )
    return (
        python.is_file()
        and Path(command()[0]) == python
        and Path(os.getenv("UVR_MODELS_DIR", FOLDER)).resolve() == FOLDER.resolve()
    )


def target(key: str) -> Path:
    return FOLDER / "MDX_Net_Models" / MODELS[key]["url"].rsplit("/", 1)[-1]


def catalog() -> dict:
    items = []
    for key, model in MODELS.items():
        path = target(key)
        state = "missing"
        if path.is_file():
            with path.open("rb") as stream:
                valid = hashlib.file_digest(stream, "sha256").hexdigest() == model["sha256"]
            state = "verified" if valid else "checksum mismatch"
        items.append(dict(id=key, name=f"UVR-MDX-NET Inst HQ {key[-1]}", state=state))
    return {"managed": managed(), "models": items}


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
