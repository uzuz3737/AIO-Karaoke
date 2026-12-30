"""Read timed caption text from the YouTube recording without fetching its media."""

import asyncio
from urllib.parse import parse_qs, urlsplit

from yt_dlp import YoutubeDL
from yt_dlp.networking import Request

from .errors import YouTubeError
from .lyrics import MAX_TEXT, LyricsTrack, parse_timed_text
from .youtube import normalize_youtube_url


async def fetch_youtube_captions(source_url: str) -> LyricsTrack | None:
    try:
        return await asyncio.wait_for(asyncio.to_thread(_fetch, source_url), timeout=10)
    except TimeoutError as exc:
        raise YouTubeError("YouTube captions took too long to load. Try again later.") from exc


def _fetch(source_url: str) -> LyricsTrack | None:
    url = normalize_youtube_url(source_url)
    options = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "socket_timeout": 4,
        "extractor_retries": 0,
        "writeautomaticsub": True,
        "extractor_args": {"youtube": {"skip": ["translated_subs"]}},
    }
    try:
        with YoutubeDL(options) as downloader:
            info = downloader.extract_info(url, download=False, ie_key="Youtube", process=False)
            return _read_available_track(downloader, info or {})
    except Exception as exc:
        raise YouTubeError("Could not read YouTube captions. Try again later.") from exc


def _read_available_track(downloader, info) -> LyricsTrack | None:
    automatic = info.get("automatic_captions") or {}
    original = next(
        (language.removesuffix("-orig") for language in automatic if language.endswith("-orig")),
        info.get("language"),
    )
    failure = None
    for provider, tracks in (("youtube", info.get("subtitles") or {}), ("youtube-auto", automatic)):
        # Prefer a track matching the audio language when YouTube identifies it.
        languages = sorted(tracks, key=lambda lang: lang.removesuffix("-orig") != original)
        candidate = next(
            ((language, entry) for language in languages for entry in tracks[language]
             if _is_caption_entry(entry)),
            None,
        )
        if candidate is None:
            continue
        language, entry = candidate
        try:
            headers = entry.get("http_headers") or info.get("http_headers")
            with downloader.urlopen(Request(entry["url"], headers=headers)) as response:
                data = response.read(MAX_TEXT * 4 + 1).decode("utf-8-sig")
            if len(data) > MAX_TEXT:
                raise ValueError("Caption file exceeds the text limit.")
            cues = parse_timed_text(data)
            return LyricsTrack(provider=provider, language=language.removesuffix("-orig"), cues=cues)
        except Exception as exc:
            # A published but unreadable track may still have a usable auto-caption counterpart.
            failure = exc
    if failure is not None:
        raise failure
    return None


def _is_caption_entry(entry) -> bool:
    if entry.get("ext") not in ("vtt", "srt") or not entry.get("url"):
        return False
    url = urlsplit(entry["url"])
    host = url.hostname or ""
    return (
        url.scheme == "https"
        and (host == "youtube.com" or host.endswith(".youtube.com") or host == "video.google.com")
        and url.path.endswith("/timedtext")
        and "tlang" not in parse_qs(url.query, keep_blank_values=True)
    )
