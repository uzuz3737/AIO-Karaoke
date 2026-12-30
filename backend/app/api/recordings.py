import shutil
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..database import SessionLocal, get_db
from ..models import Alignment, Lyrics, ProcessingJob, Recording, Song
from ..schemas import JobRead, ProcessRequest, RecordingCreate, RecordingRead
from ..services.audio import AudioService
from ..services.errors import YouTubeError
from ..services.storage import recording_dir
from ..services.youtube import normalize_youtube_url

router = APIRouter(prefix="/api/recordings", tags=["recordings"])


def _recording_read(db: Session, recording: Recording) -> RecordingRead:
    song = db.get(Song, recording.song_id)
    if song is None:
        raise HTTPException(status_code=404, detail="Song metadata not found")
    values = {column.name: getattr(recording, column.name) for column in Recording.__table__.columns}
    values.update(title=song.title, artist=song.artist)
    return RecordingRead(**values)


@router.post("", response_model=RecordingRead, status_code=201)
def create_recording(
    payload: RecordingCreate, db: Session = Depends(get_db)
) -> RecordingRead:
    source_url = None
    if payload.source_url:
        try:
            source_url = normalize_youtube_url(payload.source_url)
        except YouTubeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    local_path = None
    if payload.local_audio_path:
        local_path = str(Path(payload.local_audio_path).expanduser().resolve())
        if not Path(local_path).is_file():
            raise HTTPException(status_code=400, detail="Local audio file does not exist")
    if not source_url and not local_path:
        raise HTTPException(status_code=400, detail="Provide a YouTube URL or local audio path")
    if source_url:
        existing = db.scalar(select(Recording).where(Recording.source_url == source_url))
        if existing:
            return _recording_read(db, existing)
    if local_path:
        existing = db.scalar(select(Recording).where(Recording.local_audio_path == local_path))
        if existing:
            return _recording_read(db, existing)

    song = Song(title=payload.title, artist=payload.artist)
    db.add(song)
    db.flush()
    recording = Recording(
        song_id=song.id,
        source_url=source_url,
        local_audio_path=local_path,
        duration=payload.duration,
        thumbnail_url=payload.thumbnail_url,
        recording_type=payload.recording_type,
    )
    db.add(recording)
    db.commit()
    db.refresh(recording)
    return _recording_read(db, recording)


@router.get("", response_model=list[RecordingRead])
def list_recordings(db: Session = Depends(get_db)) -> list[RecordingRead]:
    recordings = db.scalars(select(Recording).order_by(Recording.id.desc())).all()
    return [_recording_read(db, recording) for recording in recordings]


@router.delete("")
def delete_all_recordings(
    confirm: bool, request: Request, db: Session = Depends(get_db)
) -> dict[str, int]:
    if not confirm:
        raise HTTPException(status_code=400, detail="Confirmation required")
    manager = request.app.state.job_manager
    active = db.scalar(
        select(ProcessingJob.id).where(
            ProcessingJob.recording_id.is_not(None),
            ProcessingJob.status.in_(("pending", "running")),
        )
    )
    if active is not None:
        raise HTTPException(
            status_code=409,
            detail="Cannot delete recordings while processing jobs are active",
        )
    recordings = list(db.scalars(select(Recording)).all())
    for recording in recordings:
        if manager.has_active_recording(recording.id):
            raise HTTPException(
                status_code=409,
                detail="Cannot delete recordings while processing jobs are active",
            )
    recording_ids = [recording.id for recording in recordings]
    if not recording_ids:
        return {"cleared": 0}
    db.execute(delete(Alignment).where(Alignment.recording_id.in_(recording_ids)))
    db.execute(delete(Lyrics).where(Lyrics.recording_id.in_(recording_ids)))
    db.execute(delete(ProcessingJob).where(ProcessingJob.recording_id.in_(recording_ids)))
    db.execute(delete(Recording).where(Recording.id.in_(recording_ids)))
    orphan_song_ids = list(
        db.scalars(
            select(Song.id).where(
                ~Song.id.in_(select(Recording.song_id))
            )
        ).all()
    )
    if orphan_song_ids:
        db.execute(delete(Lyrics).where(Lyrics.song_id.in_(orphan_song_ids)))
        db.execute(delete(Song).where(Song.id.in_(orphan_song_ids)))
    db.commit()
    for recording_id in recording_ids:
        shutil.rmtree(recording_dir(recording_id), ignore_errors=True)
    return {"cleared": len(recording_ids)}


@router.get("/{recording_id}", response_model=RecordingRead)
def get_recording(recording_id: int, db: Session = Depends(get_db)) -> RecordingRead:
    recording = db.get(Recording, recording_id)
    if recording is None:
        raise HTTPException(status_code=404, detail="Recording not found")
    return _recording_read(db, recording)


@router.get("/{recording_id}/audio/{stem}")
def get_recording_audio(
    recording_id: int,
    stem: Literal["normalized", "vocals", "instrumental"],
) -> FileResponse:
    with SessionLocal() as db:
        recording = db.get(Recording, recording_id)
        if recording is None:
            raise HTTPException(status_code=404, detail="Recording not found")
        path = getattr(recording, f"{stem}_path")
    if path is None:
        raise HTTPException(status_code=404, detail="Audio not found")
    audio_path = Path(path).resolve()
    try:
        audio_path.relative_to(recording_dir(recording_id).resolve())
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Audio not found") from exc
    if not audio_path.is_file():
        raise HTTPException(status_code=404, detail="Audio not found")
    return FileResponse(audio_path, media_type="audio/wav")


@router.get("/{recording_id}/video")
async def get_recording_video(recording_id: int) -> FileResponse:
    with SessionLocal() as db:
        recording = db.get(Recording, recording_id)
        if recording is None or not recording.local_audio_path:
            raise HTTPException(status_code=404, detail="Video not found")
        local_audio_path = recording.local_audio_path
        has_source_url = bool(recording.source_url)
    video_path = Path(local_audio_path).resolve()
    if has_source_url:
        try:
            video_path.relative_to(recording_dir(recording_id).resolve())
        except ValueError as exc:
            raise HTTPException(status_code=404, detail="Video not found") from exc
    if not video_path.is_file() or not await AudioService().has_video_stream(video_path):
        raise HTTPException(status_code=404, detail="Video not found")
    return FileResponse(video_path)


@router.delete("/{recording_id}")
def delete_recording(
    recording_id: int,
    confirm: bool,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, int]:
    if not confirm:
        raise HTTPException(status_code=400, detail="Confirmation required")
    recording = db.get(Recording, recording_id)
    if recording is None:
        raise HTTPException(status_code=404, detail="Recording not found")
    manager = request.app.state.job_manager
    active = db.scalar(
        select(ProcessingJob.id).where(
            ProcessingJob.recording_id == recording_id,
            ProcessingJob.status.in_(("pending", "running")),
        )
    )
    if active is not None or manager.has_active_recording(recording_id):
        raise HTTPException(
            status_code=409,
            detail="Cannot delete a recording while it has an active job",
        )
    song_id = recording.song_id
    db.execute(delete(Alignment).where(Alignment.recording_id == recording_id))
    db.execute(delete(Lyrics).where(Lyrics.recording_id == recording_id))
    db.execute(delete(ProcessingJob).where(ProcessingJob.recording_id == recording_id))
    db.delete(recording)
    db.flush()
    remaining_for_song = db.scalar(
        select(func.count()).select_from(Recording).where(Recording.song_id == song_id)
    )
    if not remaining_for_song:
        db.execute(delete(Lyrics).where(Lyrics.song_id == song_id))
        db.execute(delete(Song).where(Song.id == song_id))
    db.commit()
    shutil.rmtree(recording_dir(recording_id), ignore_errors=True)
    return {"deleted": recording_id}


@router.post("/{recording_id}/process", response_model=JobRead, status_code=202)
async def process_recording(
    recording_id: int,
    payload: ProcessRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> ProcessingJob:
    if request.app.state.components.busy:
        raise HTTPException(409, "Wait for component maintenance to finish.")
    recording = db.get(Recording, recording_id)
    if recording is None:
        raise HTTPException(status_code=404, detail="Recording not found")
    manager = request.app.state.job_manager
    active = db.scalar(
        select(ProcessingJob).where(
            ProcessingJob.recording_id == recording_id,
            ProcessingJob.status.in_(("pending", "running")),
        )
    )
    if active is not None or manager.has_active_recording(recording_id):
        raise HTTPException(status_code=409, detail="Recording already has an active job")
    if payload.download_video and (not recording.source_url or not payload.allow_download):
        raise HTTPException(400, "A YouTube source and confirmed download permission are required for stage video")
    if payload.allow_download:
        recording.download_allowed = True
    job = ProcessingJob(recording_id=recording_id, download_video=payload.download_video)
    db.add(job)
    db.commit()
    db.refresh(job)
    await manager.enqueue(job.id)
    return job
