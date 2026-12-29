"""Persist managed media relative to storage while keeping absolute paths in the API."""

import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import sqlite3
from uuid import uuid4

from sqlalchemy import Text, TypeDecorator

from ..services.storage import STORAGE_DIR, atomic_write_json, recording_dir


def portable(value: str | None) -> str | None:
    if not value:
        return value
    path = Path(value)
    if path.is_absolute() and path.is_relative_to(STORAGE_DIR / "recordings"):
        return path.relative_to(STORAGE_DIR).as_posix()
    return value


class MediaPath(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return portable(value)

    def process_result_value(self, value, dialect):
        if not value or not value.startswith("recordings/"):
            return value
        path = (STORAGE_DIR / value).resolve()
        if not path.is_relative_to(STORAGE_DIR / "recordings"):
            raise ValueError("Invalid relative recording path")
        return str(path)


def legacy_path(value: str | None, rid: int) -> str | None:
    if not value:
        return value
    # A moved library may contain either kind of absolute path.
    path = PureWindowsPath(value) if PureWindowsPath(value).drive else PurePosixPath(value)
    if not path.is_absolute() or ".." in path.parts:
        return value
    parts = path.parts[-4:]
    if parts[:2] != ("recordings", str(rid)):
        return value
    candidate = STORAGE_DIR.joinpath(*parts)
    if candidate.resolve().is_relative_to(recording_dir(rid)) and candidate.is_file():
        return candidate.relative_to(STORAGE_DIR).as_posix()
    return value


def migrate_paths(engine):
    columns = ("local_audio_path", "normalized_path", "vocals_path", "instrumental_path")
    with engine.connect() as conn:
        rows = conn.exec_driver_sql("SELECT id, " + ", ".join(columns) + " FROM recordings")
        updates = []
        for rid, *paths in rows:
            converted = [legacy_path(value, rid) for value in paths]
            if converted != paths:
                updates.append((*converted, rid))
    if not updates:
        return
    backup = STORAGE_DIR / "backups" / uuid4().hex
    backup.mkdir(parents=True)
    with engine.connect() as conn:
        dest = sqlite3.connect(backup / "karaoke.db")
        try:
            conn.connection.driver_connection.backup(dest)
        finally:
            dest.close()
    for _, normalized, vocals, instrumental, rid in updates:
        path = recording_dir(rid) / "metadata.json"
        if path.is_file():
            raw = path.read_bytes()
            try:
                data = json.loads(raw)
            except (ValueError, UnicodeError):
                continue
            if isinstance(data, dict):
                (backup / f"{rid}.json").write_bytes(raw)
                data.update(normalized=normalized, vocals=vocals, instrumental=instrumental)
                atomic_write_json(path, data)
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "UPDATE recordings SET local_audio_path=?, normalized_path=?, "
            "vocals_path=?, instrumental_path=? WHERE id=?",
            updates,
        )
