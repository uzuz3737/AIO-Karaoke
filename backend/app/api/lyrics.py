import os
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import ProcessingJob, Recording
from ..schemas import JobRead
from ..services.alignment_models import AUTO_ALIGNMENT_MODEL, FAST_ALIGNMENT_MODEL, PRESETS, model_options
from ..services.asr import asr_interpreter, mfa_command, qwen_interpreter
from ..services.errors import PipelineError, YouTubeError
from ..services.lyrics_providers import licensed_lyrics
from ..services.lyrics import (
    MAX_OFFSET, MAX_REFERENCE, MAX_TEXT, LyricReference, LyricsMatch, LyricsTrack, keep_word_timings, parse_timed_text,
    read_track, save_track, search_lyric_references, search_lyrics, to_webvtt, track_rows,
)
from ..services.youtube_captions import fetch_youtube_captions, list_youtube_captions
from .components import require_studio_origin

router = APIRouter(prefix="/api/recordings", tags=["lyrics"])


class TimedText(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    provider: Literal["import", "lrclib"] = "import"
    source_id: int | None = Field(default=None, gt=0)


class Offset(BaseModel):
    offset_ms: int = Field(ge=-MAX_OFFSET, le=MAX_OFFSET)


class CaptionSelection(BaseModel):
    track: str = Field(pattern=r"^youtube(?:-auto)?:[A-Za-z0-9-]{1,32}$")
    replace: bool = False


class TranscribeRequest(BaseModel):
    language: str | None = Field(default=None, pattern=r"^[a-z]{2,3}$")
    replace: bool = False
    engine: Literal["whisper", "whisper-large", "qwen", "mfa", "audioshake"] = "whisper"
    text: str | None = Field(default=None, max_length=MAX_REFERENCE)
    alignment_model: str | None = Field(default=None, max_length=64)
    allow_cloud: bool = False
    attribution: str | None = Field(default=None, max_length=500)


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
    if previous := read_track(db, recording_id):
        keep_word_timings(track.cues, previous)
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


@router.get("/{recording_id}/lyrics/youtube")
async def youtube_caption_languages(recording_id: int, db: Session = Depends(get_db)):
    source_url = recording_or_404(recording_id, db).source_url
    if not source_url:
        return []
    db.close()
    try:
        return await list_youtube_captions(source_url)
    except YouTubeError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.post("/{recording_id}/lyrics/youtube", response_model=LyricsTrack)
async def import_youtube_captions(
    recording_id: int, payload: CaptionSelection | None = None, db: Session = Depends(get_db),
):
    recording = recording_or_404(recording_id, db)
    source_url = recording.source_url
    if not source_url:
        raise HTTPException(409, "This recording has no YouTube source.")
    previous = read_track(db, recording_id)
    if active_job(db, recording_id):
        raise HTTPException(409, "Wait for processing to finish.")
    if previous and not (payload and payload.replace):
        raise HTTPException(409, "Confirm replacement of the saved subtitles.")
    db.close()
    try:
        track = await fetch_youtube_captions(source_url, payload.track) if payload else await fetch_youtube_captions(source_url)
    except YouTubeError as exc:
        raise HTTPException(502, str(exc)) from exc
    if track is None:
        raise HTTPException(404, "YouTube has no available captions for this recording.")
    recording = recording_or_404(recording_id, db)
    if recording.source_url != source_url or active_job(db, recording_id) or read_track(db, recording_id) != previous:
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
    return await _lookup_lrclib(search_lyrics, recording_id, title, artist, db)


@router.get("/{recording_id}/lyrics/reference", response_model=list[LyricReference])
async def lookup_lyric_reference(
    recording_id: int,
    request: Request,
    title: str = Query(min_length=1, max_length=250),
    artist: str = Query(default="", max_length=250),
    db: Session = Depends(get_db),
):
    require_studio_origin(request)
    return await _lookup_lrclib(search_lyric_references, recording_id, title, artist, db)


async def _lookup_lrclib(search, recording_id: int, title: str, artist: str, db: Session):
    title = title.strip()
    if not title:
        raise HTTPException(422, "Enter a song title.")
    recording = recording_or_404(recording_id, db)
    duration = recording.duration
    # Release the connection while waiting for the public lyric provider.
    db.close()
    try:
        return await search(title, artist.strip(), duration)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:
            raise HTTPException(429, "LRCLIB is rate limiting requests. Try again later.") from exc
        raise HTTPException(502, "LRCLIB could not complete the search.") from exc
    except (httpx.HTTPError, ValueError, ImportError) as exc:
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


@router.get("/lyrics/options")
def lyrics_options():
    return {
        "whisper": bool(asr_interpreter()), "qwen": bool(qwen_interpreter()), "mfa": bool(mfa_command()),
        "audioshake": bool(os.getenv("KARAOKE_AUDIOSHAKE_API_KEY")),
        "musixmatch": bool(os.getenv("KARAOKE_MUSIXMATCH_API_KEY")),
        "mfa_models": model_options(),
    }


@router.get("/{recording_id}/lyrics/licensed")
async def lookup_licensed_lyrics(
    recording_id: int, request: Request,
    title: str = Query(min_length=1, max_length=250),
    artist: str = Query(min_length=1, max_length=250),
    db: Session = Depends(get_db),
):
    require_studio_origin(request)
    recording_or_404(recording_id, db)
    db.close()
    try:
        return await licensed_lyrics(title.strip(), artist.strip())
    except PipelineError as exc:
        raise HTTPException(502, str(exc)) from exc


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
    require_studio_origin(request)
    text = payload.text.strip() if payload.text else None
    engine = payload.engine
    if text and any(len(line) > 2000 for line in text.splitlines()):
        raise HTTPException(422, "Keep each lyric line below 2,000 characters.")
    model = payload.alignment_model
    language = payload.language
    if engine == "mfa":
        if not text:
            raise HTTPException(422, "Provide the lyrics to align.")
        if model is None and language == "th":
            model = "thai_mfa"
        estimated = model in {AUTO_ALIGNMENT_MODEL, FAST_ALIGNMENT_MODEL}
        if not estimated and model not in PRESETS:
            raise HTTPException(422, "Choose an available local alignment model.")
        if model != FAST_ALIGNMENT_MODEL and not mfa_command():
            raise HTTPException(503, "Install local lyric alignment in Settings → Components.")
        if estimated:
            if not asr_interpreter():
                raise HTTPException(503, "Install Lyric transcription in Settings → Components.")
            language = None
        else:
            language = PRESETS[model].language
    elif engine == "audioshake":
        if not payload.allow_cloud:
            raise HTTPException(422, "Confirm sending the vocal stem and any supplied lyrics to AudioShake.")
        if payload.language and len(payload.language) != 2:
            raise HTTPException(422, "AudioShake expects a two-letter language code.")
        if not os.getenv("KARAOKE_AUDIOSHAKE_API_KEY"):
            raise HTTPException(503, "Configure AudioShake on the server.")
    else:
        if text:
            raise HTTPException(422, "Choose an alignment engine to use supplied lyric text.")
        if not (qwen_interpreter() if engine == "qwen" else asr_interpreter()):
            raise HTTPException(503, "Install the transcription engine in Settings → Components.")
    job = ProcessingJob(
        recording_id=recording_id, kind="transcription", asr_language=language,
        alignment_model=model if engine == "mfa" else None,
        replace_lyrics=payload.replace, lyrics_engine=engine, lyric_reference=text, lyrics_attribution=payload.attribution if text else None,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    await manager.enqueue(job.id)
    return job
