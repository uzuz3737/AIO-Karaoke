from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import ProcessingJob, Recording
from ..schemas import JobRead
from ..services.asr import asr_interpreter
from ..services.errors import YouTubeError
from ..services.lyrics import (
    MAX_OFFSET, MAX_TEXT, LyricsMatch, LyricsTrack, parse_timed_text,
    read_track, save_track, search_lyrics, to_webvtt, track_rows,
)
from ..services.youtube_captions import fetch_youtube_captions

router = APIRouter(prefix="/api/recordings", tags=["lyrics"])


class TimedText(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    provider: Literal["import", "lrclib"] = "import"
    source_id: int | None = Field(default=None, gt=0)


class Offset(BaseModel):
    offset_ms: int = Field(ge=-MAX_OFFSET, le=MAX_OFFSET)


class TranscribeRequest(BaseModel):
    language: str | None = Field(default=None, pattern=r"^[a-z]{2,3}$")
    replace: bool = False


def recording_or_404(recording_id: int, db: Session) -> Recording:
    recording = db.get(Recording, recording_id)
    if recording is None:
        raise HTTPException(404, "Recording not found.")
    return recording


def active_job(db: Session, recording_id: int, *, transcription_only=False):
    query = select(ProcessingJob.id).where(
        ProcessingJob.recording_id == recording_id,
        ProcessingJob.status.in_(("pending", "running")),
    )
    if transcription_only:
        query = query.where(ProcessingJob.kind == "transcription")
    return db.scalar(query.limit(1))


def check_writable(db: Session, recording_id: int) -> None:
    if active_job(db, recording_id, transcription_only=True):
        raise HTTPException(409, "Wait for transcription to finish or cancel it in Processing.")


@router.get("/{recording_id}/lyrics", response_model=LyricsTrack | None)
def get_lyrics(recording_id: int, db: Session = Depends(get_db)):
    recording_or_404(recording_id, db)
    return read_track(db, recording_id)


@router.put("/{recording_id}/lyrics", response_model=LyricsTrack)
async def put_lyrics(recording_id: int, payload: TimedText, db: Session = Depends(get_db)):
    recording = recording_or_404(recording_id, db)
    check_writable(db, recording_id)
    try:
        track = LyricsTrack(
            provider=payload.provider, source_id=payload.source_id,
            cues=parse_timed_text(payload.text, recording.duration),
        )
    except (ValueError, ValidationError) as exc:
        if isinstance(exc, ValidationError):
            raise HTTPException(422, "A subtitle cue has invalid time, duration or text.") from exc
        raise HTTPException(422, str(exc)) from exc
    save_track(db, recording, track)
    return track


@router.patch("/{recording_id}/lyrics", response_model=LyricsTrack)
async def adjust_timing(recording_id: int, payload: Offset, db: Session = Depends(get_db)):
    recording_or_404(recording_id, db)
    check_writable(db, recording_id)
    rows = track_rows(db, recording_id)
    if not rows:
        raise HTTPException(404, "Add timed lyrics before adjusting their timing.")
    lyrics, alignment = rows
    alignment.alignment_data = {**alignment.alignment_data, "offset_ms": payload.offset_ms}
    db.commit()
    return LyricsTrack(provider=lyrics.provider, **alignment.alignment_data)


@router.post("/{recording_id}/lyrics/youtube", response_model=LyricsTrack)
async def import_youtube_captions(recording_id: int, db: Session = Depends(get_db)):
    recording = recording_or_404(recording_id, db)
    source_url = recording.source_url
    if not source_url:
        raise HTTPException(409, "This recording has no YouTube source.")
    if active_job(db, recording_id) or track_rows(db, recording_id):
        raise HTTPException(409, "Import is available for recordings without saved subtitles or active processing.")
    db.close()
    try:
        track = await fetch_youtube_captions(source_url)
    except YouTubeError as exc:
        raise HTTPException(502, str(exc)) from exc
    if track is None:
        raise HTTPException(404, "YouTube has no available captions for this recording.")
    recording = recording_or_404(recording_id, db)
    if recording.source_url != source_url or active_job(db, recording_id) or track_rows(db, recording_id):
        raise HTTPException(409, "This recording changed during import. Reopen Lyrics and subtitles.")
    save_track(db, recording, track)
    return track


@router.get("/{recording_id}/lyrics/search", response_model=list[LyricsMatch])
async def lookup_lyrics(
    recording_id: int,
    title: str = Query(min_length=1, max_length=250),
    artist: str = Query(default="", max_length=250),
    db: Session = Depends(get_db),
):
    recording = recording_or_404(recording_id, db)
    duration = recording.duration
    # Release the connection while waiting for the public lyric provider.
    db.close()
    try:
        return await search_lyrics(title.strip(), artist.strip(), duration)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:
            raise HTTPException(429, "LRCLIB is rate limiting requests. Try again later.") from exc
        raise HTTPException(502, "LRCLIB could not complete the search.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "Could not reach LRCLIB or read its response.") from exc


@router.get("/{recording_id}/subtitles.vtt")
def export_subtitles(recording_id: int, db: Session = Depends(get_db)):
    recording_or_404(recording_id, db)
    track = read_track(db, recording_id)
    if not track:
        raise HTTPException(404, "No subtitles saved for this recording.")
    return Response(
        to_webvtt(track, offset_ms=track.offset_ms),
        media_type="text/vtt",
        headers={"Content-Disposition": f'attachment; filename="karaoke-{recording_id}.vtt"'},
    )


@router.post("/{recording_id}/lyrics/transcribe", status_code=202, response_model=JobRead)
async def queue_transcription(
    recording_id: int, payload: TranscribeRequest, request: Request, db: Session = Depends(get_db),
):
    if request.app.state.components.busy:
        raise HTTPException(409, "Wait for component maintenance to finish.")
    recording = recording_or_404(recording_id, db)
    if not recording.vocals_path:
        raise HTTPException(409, "Separate the track before transcribing its vocals.")
    manager = request.app.state.job_manager
    if active_job(db, recording_id) or manager.has_active_recording(recording_id):
        raise HTTPException(409, "This recording already has an active job.")
    if track_rows(db, recording_id) and not payload.replace:
        raise HTTPException(409, "Confirm that transcription can replace the saved lyrics.")
    if asr_interpreter() is None:
        raise HTTPException(503, "Install the transcription engine in Settings → Components.")
    job = ProcessingJob(
        recording_id=recording_id, kind="transcription", asr_language=payload.language,
        replace_lyrics=payload.replace,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    await manager.enqueue(job.id)
    return job
