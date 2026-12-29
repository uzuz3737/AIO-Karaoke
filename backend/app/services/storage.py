import json
import os
from pathlib import Path
from uuid import uuid4

ROOT_DIR = Path(__file__).resolve().parents[3]
STORAGE_DIR = Path(os.getenv("STORAGE_DIR", ROOT_DIR / "storage")).resolve()
STORAGE_SUBDIRS = ("downloads", "vocals", "instrumentals", "lyrics", "temporary", "recordings")
RECORDING_SUBDIRS = ("source", "normalized", "vocals", "instrumentals", "temporary")


def ensure_storage() -> None:
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    for name in STORAGE_SUBDIRS:
        (STORAGE_DIR / name).mkdir(parents=True, exist_ok=True)


def recording_dir(recording_id: int) -> Path:
    return STORAGE_DIR / "recordings" / str(recording_id)


def ensure_recording_dirs(recording_id: int) -> Path:
    root = recording_dir(recording_id)
    for name in RECORDING_SUBDIRS:
        (root / name).mkdir(parents=True, exist_ok=True)
    return root


def atomic_write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)
