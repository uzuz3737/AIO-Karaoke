"""Read timed caption text from the YouTube recording without fetching its media."""

import asyncio
from urllib.parse import parse_qs, urlsplit

from yt_dlp import YoutubeDL
from yt_dlp.networking import Request

from .errors import YouTubeError
from .lyrics import MAX_TEXT, LyricsTrack, parse_timed_text
from .youtube import normalize_youtube_url


async def fetch_youtube_captions(source_url: str, selection: str | None = None) -> LyricsTrack | None:
    return await _request(source_url, selection, False)


async def list_youtube_captions(source_url: str) -> list[dict]:
    return await _request(source_url, None, True)


async def _request(source_url, selection, list_only):
    try:
        return await asyncio.wait_for(asyncio.to_thread(_fetch, source_url, selection, list_only), timeout=12)
    except TimeoutError as exc:
        raise YouTubeError("YouTube captions took too long to load. Try again later.") from exc


def _fetch(source_url: str, selection: str | None = None, list_only: bool = False):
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
            return _read_available_track(downloader, info or {}, selection, list_only)
    except Exception as exc:
        raise YouTubeError("Could not read YouTube captions. Try again later.") from exc


def _read_available_track(downloader, info, selection, list_only):
    automatic = info.get("automatic_captions") or {}
    original = next(
        (language.removesuffix("-orig") for language in automatic if language.endswith("-orig")),
        info.get("language"),
    )
    choices = {}
    for provider, tracks in (("youtube", info.get("subtitles") or {}), ("youtube-auto", automatic)):
        # Prefer a track matching the audio language when YouTube identifies it.
        languages = sorted(tracks, key=lambda lang: lang.removesuffix("-orig") != original)
        for code in languages:
            if entry := next((entry for entry in tracks[code] if _is_caption_entry(entry)), None):
                language = code.removesuffix("-orig")
                choices.setdefault(f"{provider}:{language}", (provider, language, entry))
    if list_only:
        return [dict(id=key, language=language, automatic=provider == "youtube-auto", name=entry.get("name"))
                for key, (provider, language, entry) in choices.items()]
    failure = None
    attempted = set()
    for key, (provider, language, entry) in choices.items():
        if (selection and key != selection) or provider in attempted:
            continue
        attempted.add(provider)
        try:
            headers = entry.get("http_headers") or info.get("http_headers")
            with downloader.urlopen(Request(entry["url"], headers=headers)) as response:
                data = response.read(MAX_TEXT * 4 + 1).decode("utf-8-sig")
            if len(data) > MAX_TEXT:
                raise ValueError("Caption file exceeds the text limit.")
            cues = parse_timed_text(data)
            return LyricsTrack(provider=provider, language=language, cues=cues)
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
