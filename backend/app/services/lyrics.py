"""Store line-timed subtitles against a recording's playback clock."""

import html
import json
import re
from typing import Literal, get_args

import httpx
from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Alignment, Lyrics, Recording

MAX_TEXT = 300_000
MAX_REFERENCE = 20_000
MAX_CUES = 3_000
MAX_TIME = 86_400_000
MAX_OFFSET = 30_000
LRC_TIMESTAMP = re.compile(r"\[(\d{1,4}):([0-5]\d)(?:[.:](\d{1,3}))?\]")
CUE_TIMESTAMP = re.compile(r"(?:(\d{1,3}):)?([0-5]\d):([0-5]\d)[.,](\d{3})")
Provider = Literal["import", "lrclib", "faster-whisper", "youtube", "youtube-auto", "qwen", "mfa", "audioshake"]
PROVIDERS = get_args(Provider)


class WordTiming(BaseModel):
    start_ms: int = Field(ge=0, lt=MAX_TIME)
    end_ms: int = Field(gt=0, le=MAX_TIME)
    start_char: int = Field(ge=0, lt=2000)
    end_char: int = Field(gt=0, le=2000)


class Cue(BaseModel):
    start_ms: int = Field(ge=0, lt=MAX_TIME)
    end_ms: int = Field(gt=0, le=MAX_TIME)
    text: str = Field(min_length=1, max_length=2000)
    words: list[WordTiming] = Field(default_factory=list, max_length=2000)

    @model_validator(mode="after")
    def positive_duration(self):
        if self.end_ms <= self.start_ms:
            raise ValueError("Subtitle end must be after its start.")
        previous_char = 0
        previous_time = self.start_ms
        for word in self.words:
            if not (
                previous_char <= word.start_char < word.end_char <= len(self.text)
                and previous_time <= word.start_ms < word.end_ms <= self.end_ms
            ):
                raise ValueError("Word timing must follow the text order and stay within the cue.")
            previous_char, previous_time = word.end_char, word.start_ms
        return self

    def shifted(self, offset_ms: int, *, limit_ms: int = MAX_TIME):
        start = max(0, self.start_ms + offset_ms)
        end = min(limit_ms, self.end_ms + offset_ms)
        if end <= start:
            return None
        return Cue(
            start_ms=start, end_ms=end, text=self.text,
            words=[
                WordTiming(
                    start_ms=max(start, word.start_ms + offset_ms),
                    end_ms=min(end, word.end_ms + offset_ms),
                    start_char=word.start_char, end_char=word.end_char,
                )
                for word in self.words if word.end_ms + offset_ms > start and word.start_ms + offset_ms < end
            ],
        )


class LyricsTrack(BaseModel):
    provider: Provider
    language: str | None = None
    source_id: int | None = None
    offset_ms: int = Field(default=0, ge=-MAX_OFFSET, le=MAX_OFFSET)
    cues: list[Cue] = Field(min_length=1, max_length=MAX_CUES)
    attribution: str | None = None
    alignment_model: str | None = None
    alignment_models_used: list[str] = Field(default_factory=list)
    estimated_cue_count: int = Field(default=0, ge=0, le=MAX_CUES)
    whisper_device: Literal["cpu", "cuda", "mps"] | None = None
    unmatched_lines: list[str] = Field(default_factory=list)


class LyricsMatch(BaseModel):
    id: int
    trackName: str
    artistName: str
    duration: float = Field(ge=0)
    syncedLyrics: str = Field(min_length=1, max_length=MAX_TEXT)


class LyricReference(BaseModel):
    id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=500)
    artist: str = Field(max_length=500)
    album: str | None = Field(default=None, max_length=500)
    duration: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    text: str = Field(min_length=1, max_length=MAX_REFERENCE)
    attribution: str = "LRCLIB"


def _clean_text(text: str) -> str:
    return "\n".join(
        line.strip() for line in html.unescape(re.sub(r"<[^>]*>", "", text)).splitlines()
        if line.strip()
    )


def _lrc_cues(text: str, duration_ms: int | None) -> list[Cue]:
    offset = re.search(r"^\s*\[offset:([+-]?\d{1,7})\]\s*$", text, re.I | re.M)
    shift = int(offset[1]) if offset else 0
    lines: dict[int, list[str]] = {}
    for line in text.splitlines():
        stamps = list(LRC_TIMESTAMP.finditer(line))
        if not stamps:
            continue
        words = _clean_text(line[stamps[-1].end():])
        for stamp in stamps:
            minutes, seconds, fraction = stamp.groups()
            position = max(0, (int(minutes) * 60 + int(seconds)) * 1000
                           + int((fraction or "0").ljust(3, "0")) + shift)
            lines.setdefault(position, [])
            if words and words not in lines[position]:
                lines[position].append(words)
            if len(lines) > MAX_CUES:
                raise ValueError("This subtitle file contains too many timestamps.")
    timestamps = sorted(lines)
    cues = []
    for index, start in enumerate(timestamps):
        if not lines[start]:
            continue
        end = timestamps[index + 1] if index + 1 < len(timestamps) else (
            duration_ms if duration_ms and duration_ms > start else start + 4000
        )
        cues.append(Cue(start_ms=start, end_ms=end, text="\n".join(lines[start])))
    return cues


def _timestamp_ms(text: str) -> int | None:
    match = CUE_TIMESTAMP.fullmatch(text)
    if not match:
        return None
    hours, minutes, seconds, milliseconds = match.groups()
    return ((int(hours or 0) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(milliseconds)


def _subtitle_cues(text: str) -> list[Cue]:
    cues = []
    for block in re.split(r"\n[ \t]*\n", text):
        lines = block.strip().splitlines()
        if not lines or lines[0].startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue
        for index, line in enumerate(lines[:2]):
            match = re.fullmatch(r"(\S+)\s+-->\s+(\S+)(?:\s+.*)?", line.strip())
            if not match:
                continue
            start, end = (_timestamp_ms(value) for value in match.groups())
            words = _clean_text("\n".join(lines[index + 1:]))
            if start is None or end is None:
                raise ValueError("An SRT or WebVTT timestamp is invalid.")
            if words:
                cues.append(Cue(start_ms=start, end_ms=end, text=words))
            break
        if len(cues) > MAX_CUES:
            raise ValueError("This subtitle file contains too many cues.")
    return cues


def parse_timed_text(text: str, duration: float | None = None) -> list[Cue]:
    text = text.strip("\ufeff \r\n\t").replace("\r\n", "\n").replace("\r", "\n")
    cues = _subtitle_cues(text) if text.startswith("WEBVTT") or " --> " in text else (
        _lrc_cues(text, round(duration * 1000) if duration else None)
    )
    if not cues:
        raise ValueError("No timed subtitles found. Use LRC, SRT or WebVTT with timestamps.")
    return sorted(cues, key=lambda cue: cue.start_ms)


def track_rows(db: Session, recording_id: int) -> tuple[Lyrics, Alignment] | None:
    return db.execute(
        select(Lyrics, Alignment)
        .join(Alignment, Alignment.lyrics_id == Lyrics.id)
        .where(
            Lyrics.recording_id == recording_id,
            Alignment.recording_id == recording_id,
            Lyrics.provider.in_(PROVIDERS),
        )
        .order_by(Alignment.id.desc())
        .limit(1)
    ).one_or_none()


def read_track(db: Session, recording_id: int) -> LyricsTrack | None:
    rows = track_rows(db, recording_id)
    if rows:
        lyrics, alignment = rows
        return LyricsTrack(provider=lyrics.provider, **alignment.alignment_data)
    return None


def keep_word_timings(cues: list[Cue], previous: LyricsTrack) -> None:
    # The timed-text editor includes the track's saved offset in its timestamps.
    existing = {}
    for cue in previous.cues:
        if cue.words and (shifted := cue.shifted(previous.offset_ms)):
            existing[(shifted.start_ms, shifted.end_ms, shifted.text)] = shifted.words
    for cue in cues:
        if not cue.words:
            cue.words = existing.get((cue.start_ms, cue.end_ms, cue.text), [])


def save_track(db: Session, recording: Recording, track: LyricsTrack, model: str = "") -> None:
    rows = track_rows(db, recording.id)
    if rows:
        lyrics, alignment = rows
    else:
        lyrics = Lyrics(recording_id=recording.id, song_id=recording.song_id)
        db.add(lyrics)
        alignment = Alignment(recording_id=recording.id)
    lyrics.text = "\n".join(cue.text for cue in track.cues)
    lyrics.language = track.language or "und"
    lyrics.provider = track.provider
    lyrics.is_synchronized = True
    db.flush()
    alignment.lyrics_id = lyrics.id
    alignment.model_name = model or "timed text"
    alignment.model_version = "1"
    alignment.alignment_data = track.model_dump(exclude={"provider"})
    db.add(alignment)
    db.commit()


def _vtt_time(milliseconds: int) -> str:
    seconds, remainder = divmod(milliseconds, 1000)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{remainder:03d}"


def to_webvtt(track: LyricsTrack, *, offset_ms: int) -> str:
    parts = ["WEBVTT\n"]
    for cue in track.cues:
        end = cue.end_ms + offset_ms
        if end <= 0:
            continue
        start = max(0, cue.start_ms + offset_ms)
        parts.append(f"{_vtt_time(start)} --> {_vtt_time(end)}\n{html.escape(cue.text, quote=False)}\n")
    return "\n".join(parts)


async def _fetch_lyric_matches(title: str, artist: str) -> list:
    params = {"track_name": title}
    if artist:
        params["artist_name"] = artist
    headers = {"User-Agent": "AIO Karaoke (https://github.com/uzuz3737/AIO-Karaoke)"}
    async with httpx.AsyncClient(timeout=8, headers=headers) as client:
        async with client.stream("GET", "https://lrclib.net/api/search", params=params) as response:
            response.raise_for_status()
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > 2_000_000:
                    raise ValueError("The lyric provider returned too much data.")
    payload = json.loads(body)
    if not isinstance(payload, list):
        raise ValueError("Invalid response from the lyric provider.")
    return payload


async def search_lyrics(title: str, artist: str, duration: float | None) -> list[LyricsMatch]:
    matches = []
    for item in await _fetch_lyric_matches(title, artist):
        try:
            matches.append(LyricsMatch.model_validate(item))
        except ValidationError:
            continue
    if duration:
        matches.sort(key=lambda match: abs(match.duration - duration))
    return matches[:10]


async def search_lyric_references(title: str, artist: str, duration: float | None) -> list[LyricReference]:
    matches: dict[int, LyricReference] = {}
    for item in await _fetch_lyric_matches(title, artist):
        if not isinstance(item, dict) or item.get("instrumental"):
            continue
        plain = item.get("plainLyrics")
        text = plain.strip() if isinstance(plain, str) else ""
        try:
            if not text:
                timed = item.get("syncedLyrics")
                if not isinstance(timed, str) or not timed.strip() or len(timed) > MAX_TEXT:
                    continue
                # Keep repeated lines in performance order and discard the other recording's timing.
                text = "\n".join(cue.text for cue in parse_timed_text(timed))
            if any(len(line) > 2000 for line in text.splitlines()):
                continue
            match = LyricReference(
                id=item.get("id"), title=item.get("trackName"), artist=item.get("artistName") or "",
                album=item.get("albumName"), duration=item.get("duration"), text=text,
            )
        except ValueError:
            continue
        matches.setdefault(match.id, match)
    ranked = list(matches.values())
    if duration:
        ranked.sort(key=lambda match: abs(match.duration - duration) if match.duration else float("inf"))
    return ranked[:10]
