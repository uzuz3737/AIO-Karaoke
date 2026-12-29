import os
import re
from typing import Any
from urllib.parse import parse_qs, urlparse

from .errors import YouTubeError

_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}


def normalize_youtube_url(value: str) -> str:
    parsed = urlparse(value.strip())
    host = (parsed.hostname or "").lower()
    path_parts = [part for part in parsed.path.split("/") if part]
    video_id = ""
    if host in {"youtu.be", "www.youtu.be"} and path_parts:
        video_id = path_parts[0]
    elif host in _YOUTUBE_HOSTS:
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [""])[0]
        elif len(path_parts) >= 2 and path_parts[0] in {"shorts", "embed", "live", "v"}:
            video_id = path_parts[1]
    if not _VIDEO_ID.fullmatch(video_id):
        raise YouTubeError("Enter a valid YouTube video URL")
    return f"https://www.youtube.com/watch?v={video_id}"


def is_youtube_url(value: str) -> bool:
    try:
        normalize_youtube_url(value)
        return True
    except YouTubeError:
        return False


class YouTubeService:
    def __init__(self, provider: str = "yt-dlp") -> None:
        if provider.lower() != "yt-dlp":
            raise YouTubeError(f"Unsupported search provider: {provider}")
        self.provider = provider.lower()

    def search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        query = query.strip()
        if not query:
            raise YouTubeError("Enter a song title, artist, or YouTube URL")
        if is_youtube_url(query):
            info = self._extract(normalize_youtube_url(query))
            entries = info.get("entries") or []
            if entries:
                info = entries[0]
            return [self._metadata(info)]
        if query.startswith(("http://", "https://")):
            raise YouTubeError("Only YouTube video URLs are supported")
        info = self._extract(f"ytsearch{limit}:{query}")
        entries = info.get("entries") or []
        return [self._metadata(entry) for entry in entries if entry and entry.get("id")]

    def _extract(self, target: str) -> dict[str, Any]:
        try:
            from yt_dlp import YoutubeDL

            options = {
                "quiet": True,
                "no_warnings": True,
                "skip_download": True,
                "noplaylist": True,
            }
            with YoutubeDL(options) as downloader:
                info = downloader.extract_info(target, download=False)
        except Exception as exc:
            raise YouTubeError(f"YouTube request failed: {exc}") from exc
        if not info:
            raise YouTubeError("YouTube returned no recording information")
        return info

    @staticmethod
    def _metadata(info: dict[str, Any]) -> dict[str, Any]:
        video_id = str(info.get("id") or "")
        if not _VIDEO_ID.fullmatch(video_id):
            raise YouTubeError("YouTube returned an invalid video identifier")
        thumbnails = info.get("thumbnails") or []
        thumbnail = info.get("thumbnail") or (
            thumbnails[-1].get("url") if thumbnails and thumbnails[-1].get("url") else None
        )
        duration = info.get("duration")
        return {
            "video_id": video_id,
            "title": info.get("title") or "Unknown recording",
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "thumbnail_url": thumbnail,
            "channel": info.get("channel") or info.get("uploader") or "",
            "duration": float(duration) if duration is not None else None,
        }


def get_youtube_service() -> YouTubeService:
    return YouTubeService(os.getenv("YOUTUBE_SEARCH_PROVIDER", "yt-dlp"))
