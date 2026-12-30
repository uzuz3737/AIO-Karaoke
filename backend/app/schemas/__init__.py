from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class JobCreate(BaseModel):
    recording_id: int | None = Field(default=None, ge=1)


class JobRead(BaseModel):
    id: int
    recording_id: int | None
    kind: str = "separation"
    current_stage: str
    progress: int
    metrics: dict | None = None
    started_at: datetime | None = None
    status: str
    error_message: str | None
    cancel_requested: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SearchResult(BaseModel):
    video_id: str
    title: str
    url: str
    thumbnail_url: str | None = None
    channel: str = ""
    duration: float | None = None


class RecordingCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    artist: str = Field(default="", max_length=255)
    source_url: str | None = None
    local_audio_path: str | None = None
    duration: float | None = Field(default=None, ge=0)
    thumbnail_url: str | None = None
    recording_type: str = Field(default="original", max_length=32)


class ProcessRequest(BaseModel):
    allow_download: bool = False
    download_video: bool = False


class SettingsUpdate(BaseModel):
    engine: str = "uvr6"
    method: str = "mdx"
    model_name: str = Field(min_length=3, max_length=101)
    device: str = Field(min_length=1, max_length=20)


class RecordingRead(BaseModel):
    id: int
    song_id: int
    title: str
    artist: str
    source_url: str | None
    duration: float | None
    recording_type: str
    local_audio_path: str | None
    video_id: str | None
    thumbnail_url: str | None
    download_allowed: bool
    normalized_path: str | None
    vocals_path: str | None
    instrumental_path: str | None
    sample_rate: int | None
    channels: int | None
    model_name: str | None
    model_version: str | None
    created_at: datetime
