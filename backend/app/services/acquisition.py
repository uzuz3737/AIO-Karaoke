import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from .errors import AcquisitionError, CancellationRequested
from .storage import ensure_recording_dirs
from .youtube import normalize_youtube_url

_SOURCE_EXTENSIONS = {
    ".aac", ".flac", ".m4a", ".mp3", ".ogg", ".opus", ".wav", ".webm",
    ".mp4", ".mkv", ".mov",
}


# AVC/AAC MP4 plays in the desktop and mobile Stage player. Require known
# dimensions on every video alternative, including the combined fallback.
_VIDEO_LIMIT = "[height<=1080][width<=1920][vcodec^=avc1]"
_VIDEO_FORMAT = (
    f"bestvideo[ext=mp4]{_VIDEO_LIMIT}+bestaudio[ext=m4a][acodec^=mp4a]"
    f"/best[ext=mp4]{_VIDEO_LIMIT}[acodec^=mp4a]"
)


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
        result = self._download(
            canonical_url, source_dir, "audio", "bestaudio", progress, should_cancel,
        )
        if progress:
            progress(100)
        return result

    def download_video(
        self,
        url: str,
        recording_id: int,
        progress: Callable[..., None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> Path:
        canonical_url = normalize_youtube_url(url)
        root = ensure_recording_dirs(recording_id)
        # Existing video files can come from older releases with different limits.
        # Reuse only a previously saved stage download after checking its streams.
        dest = root / "source" / "stage.1080p.video.mp4"
        if dest.is_file():
            self._verify_stage_video(dest)
            return dest
        with TemporaryDirectory(prefix="stage-video-", dir=root / "temporary") as folder:
            result = self._download(
                canonical_url, Path(folder), "video", _VIDEO_FORMAT, progress, should_cancel,
            )
            self._verify_stage_video(result)
            if should_cancel and should_cancel():
                raise CancellationRequested("Download cancelled")
            result.replace(dest)
        if progress:
            progress(100)
        return dest

    def _download(self, canonical_url, source_dir, kind, format_selector, progress, should_cancel):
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
            "format": format_selector,
            "outtmpl": str(source_dir / f"%(id)s.{kind}.%(ext)s"),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "restrictfilenames": True,
            "progress_hooks": [hook],
        }
        if kind == "video":
            options["merge_output_format"] = "mp4"
        try:
            from yt_dlp import YoutubeDL

            with YoutubeDL(options) as downloader:
                downloader.download([canonical_url])
        except Exception as exc:
            self._remove_partial_files(source_dir)
            if should_cancel and should_cancel():
                raise CancellationRequested("Download cancelled") from exc
            raise AcquisitionError(f"{kind.capitalize()} download failed: {exc}") from exc

        if kind == "video":
            files = sorted(source_dir.glob("*.video.mp4"))
        else:
            files = self._source_files(source_dir)
        if not files:
            self._remove_partial_files(source_dir)
            raise AcquisitionError(f"yt-dlp finished without producing a {kind} source file")
        return files[0]

    @staticmethod
    def _verify_stage_video(path: Path) -> None:
        try:
            output = subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries",
                 "stream=codec_type,codec_name,width,height", "-of", "json", str(path)],
                timeout=20,
                stderr=subprocess.DEVNULL,
            )
            streams = json.loads(output)["streams"]
            video = next(stream for stream in streams if stream["codec_type"] == "video")
            valid = (
                video["codec_name"] == "h264"
                and 0 < video["height"] <= 1080
                and 0 < video["width"] <= 1920
                and any(stream["codec_type"] == "audio" and stream["codec_name"] == "aac"
                        for stream in streams)
            )
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, StopIteration):
            valid = False
        if not valid:
            raise AcquisitionError("Stage video must be an H.264/AAC MP4 at 1080p or below.")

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
