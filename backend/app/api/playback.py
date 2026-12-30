"""One host session per library. Refuse stale writes from a second browser."""

from threading import Lock
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..services.storage import STORAGE_DIR, atomic_write_json

router = APIRouter(prefix="/api/playback", tags=["playback"])
path = STORAGE_DIR / "playback.json"
lock = Lock()


class Entry(BaseModel):
    id: int = Field(gt=0)
    created: str = Field(max_length=64)
    singer: str = Field(max_length=80, default="")


class Playlist(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    songs: list[Entry] = Field(max_length=2000)


class Playback(BaseModel):
    revision: int = Field(ge=0, default=0)
    current: Entry | None = None
    queue: list[Entry] = Field(default_factory=list, max_length=2000)
    favorites: list[Entry] = Field(default_factory=list, max_length=10000)
    history: list[Entry] = Field(default_factory=list, max_length=100)
    playlists: list[Playlist] = Field(default_factory=list, max_length=200)
    repeat: Literal["off", "one", "all"] = "off"
    countdown: int = Field(default=0, ge=0, le=30)


@router.get("")
def read() -> Playback:
    return Playback.model_validate_json(path.read_bytes()) if path.exists() else Playback()


@router.put("")
def save(session: Playback) -> Playback:
    with lock:
        if read().revision != session.revision:
            raise HTTPException(
                409, "Another window changed playback. Reload to restore its queue."
            )
        session.revision += 1
        atomic_write_json(path, session.model_dump())
    return session
