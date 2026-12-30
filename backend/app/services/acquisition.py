from collections.abc import Callable
from pathlib import Path

from .errors import AcquisitionError, CancellationRequested
from .storage import ensure_recording_dirs
from .youtube import normalize_youtube_url

_SOURCE_EXTENSIONS = {
    ".aac", ".flac", ".m4a", ".mp3", ".ogg", ".opus", ".wav", ".webm",
    ".mp4", ".mkv", ".mov",
}


class AcquisitionService:
    def download(
        self,
        url: str,
        recording_id: int,
        progress: Callable[..., None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> Path:
        canonical_url = normalize_youtube_url(url)
        source_dir = ensure_recording_dirs(recording_id) / "source"
        existing = self._source_files(source_dir)
        if existing:
            return existing[0]

        def hook(data: dict) -> None:
            if should_cancel and should_cancel():
                raise CancellationRequested("Download cancelled")
            if data.get("status") == "downloading" and progress:
                total = data.get("total_bytes") or data.get("total_bytes_estimate")
                downloaded = data.get("downloaded_bytes", 0)
                progress(
                    min(95, round(downloaded * 100 / total)) if total else 0,
                    downloaded=downloaded,
                    total=total,
                    speed=data.get("speed"),
                    eta_seconds=data.get("eta"),
                )
            elif data.get("status") == "finished" and progress:
                progress(95)

        options = {
            "format": "bestaudio",
            "outtmpl": str(source_dir / "%(id)s.audio.%(ext)s"),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "restrictfilenames": True,
            "progress_hooks": [hook],
        }
        try:
            from yt_dlp import YoutubeDL

            with YoutubeDL(options) as downloader:
                downloader.download([canonical_url])
        except Exception as exc:
            self._remove_partial_files(source_dir)
            if should_cancel and should_cancel():
                raise CancellationRequested("Download cancelled") from exc
            raise AcquisitionError(f"Audio-only download failed: {exc}") from exc

        files = self._source_files(source_dir)
        if not files:
            self._remove_partial_files(source_dir)
            raise AcquisitionError("yt-dlp finished without producing a source file")
        if progress:
            progress(100)
        return files[0]

    @staticmethod
    def _source_files(source_dir: Path) -> list[Path]:
        return sorted(
            path
            for path in source_dir.iterdir()
            if path.is_file()
            and path.suffix.lower() in _SOURCE_EXTENSIONS
            and path.stat().st_size > 0
            and not path.name.endswith((".part", ".ytdl"))
        )

    @staticmethod
    def _remove_partial_files(source_dir: Path) -> None:
        for path in source_dir.iterdir():
            if path.is_file() and path.name.endswith((".part", ".ytdl", ".part-Frag0")):
                path.unlink(missing_ok=True)
