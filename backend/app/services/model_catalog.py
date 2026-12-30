"""Bridge the studio API to the project-managed UVR installation."""

import hashlib
import json
import os
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from threading import Lock
from time import monotonic

from .storage import ROOT_DIR
from .uvr import command, managed_interpreters

MANIFEST = json.loads((ROOT_DIR / "scripts/tools.lock.json").read_text("utf8"))["uvr6"]
MODELS = {"hq5": MANIFEST["model"], "hq4": MANIFEST["hq4"]}
FOLDER = ROOT_DIR / "models/uvr6"
lock = Lock()
_transfer = None


def transfer_status():
    transfer = _transfer
    if transfer is None:
        return None
    key, started, progress, path = transfer
    try:
        progress = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return {"id": key, "elapsed": int(monotonic() - started), **progress}


def install_with_progress(key, action):
    global _transfer
    with tempfile.TemporaryDirectory(prefix="karaoke-model-") as folder:
        _transfer = (key, monotonic(), {}, Path(folder) / "progress.json")
        try:
            return action(key)
        finally:
            _transfer = None


def managed() -> bool:
    python = Path(command()[0])
    return (
        python in managed_interpreters()
        and python.is_file()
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
    args = [command()[0], str(ROOT_DIR / "scripts/uvr_catalog.py")]
    if key is not None:
        args.append(key)
    env = {**os.environ, "KARAOKE_COMPONENT_PROGRESS": str(_transfer[3])} if key and _transfer else None
    return json.loads(subprocess.check_output(args, timeout=3600 if key else 20, env=env))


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
                length = getattr(response, "headers", {}).get("Content-Length", "")
                total = int(length) if length.isdecimal() and int(length) > 0 else None
                start = monotonic()
                progress = _transfer[2] if _transfer else {}
                progress.update(phase="download", asset=path.name, downloaded=0, total=total)
                while chunk := response.read(1024 * 1024):
                    if out.tell() + len(chunk) > 128 * 1024**2:
                        raise ValueError("Model exceeded size limit")
                    digest.update(chunk)
                    out.write(chunk)
                    received = out.tell()
                    speed = received / max(.1, monotonic() - start)
                    progress.update(downloaded=received, speed=speed,
                                    eta=max(0, total - received) / speed if total else None)
            progress.update(phase="finalize")
            if digest.hexdigest() != record["sha256"]:
                raise ValueError("Model checksum mismatch")
            if path.exists():
                raise FileExistsError
            part.replace(path)
