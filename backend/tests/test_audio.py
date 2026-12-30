import asyncio
import wave
from pathlib import Path

import pytest

from app.services.audio import AudioService
from app.services.errors import AudioError, YouTubeError
from app.services.storage import recording_dir
from app.services.youtube import normalize_youtube_url


def make_wav(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(22050)
        output.writeframes(b"\x00\x00" * 2205)


def test_youtube_url_validation() -> None:
    assert normalize_youtube_url("https://youtu.be/dQw4w9WgXcQ") == (
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    )
    assert normalize_youtube_url(
        "https://www.youtube.com/shorts/dQw4w9WgXcQ"
    ).endswith("dQw4w9WgXcQ")
    with pytest.raises(YouTubeError):
        normalize_youtube_url("https://example.com/watch?v=dQw4w9WgXcQ")


def test_metadata_extraction_is_offline() -> None:
    from app.services.youtube import YouTubeService

    result = YouTubeService._metadata(
        {
            "id": "dQw4w9WgXcQ",
            "title": "Test recording",
            "channel": "Test channel",
            "duration": 123,
            "thumbnail": "https://img.example/test.jpg",
        }
    )
    assert result["title"] == "Test recording"
    assert result["channel"] == "Test channel"
    assert result["duration"] == 123


def test_search_preserves_result_entries(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.youtube import YouTubeService

    service = YouTubeService()
    monkeypatch.setattr(
        service,
        "_extract",
        lambda target: {
            "entries": [
                {"id": "dQw4w9WgXcQ", "title": "First"},
                {"id": "abcdefghijk", "title": "Second"},
            ]
        },
    )
    assert len(service.search("test song")) == 2
    with pytest.raises(YouTubeError):
        service.search("https://example.com/not-youtube")


def test_storage_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import storage

    monkeypatch.setattr(storage, "STORAGE_DIR", tmp_path)
    assert recording_dir(42) == tmp_path / "recordings" / "42"


def test_ffmpeg_normalization(tmp_path: Path) -> None:
    source = tmp_path / "source.wav"
    target = tmp_path / "normalized.wav"
    make_wav(source)
    info = asyncio.run(AudioService().normalize(source, target))
    assert target.is_file()
    assert info.sample_rate == 44100
    assert info.channels == 2
    assert info.duration > 0


def test_ffmpeg_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(AudioError):
        asyncio.run(AudioService().probe(tmp_path / "missing.wav"))


def test_authorized_acquisition_only_requests_audio(tmp_path, monkeypatch):
    import yt_dlp
    from unittest.mock import MagicMock

    from app.services import acquisition, storage

    monkeypatch.setattr(storage, "STORAGE_DIR", tmp_path)
    fake = MagicMock()
    monkeypatch.setattr(yt_dlp, "YoutubeDL", fake)

    def download(urls):
        assert urls == ["https://www.youtube.com/watch?v=testembed01"]
        fake.call_args.args[0]["progress_hooks"][0]({
            "status": "downloading", "downloaded_bytes": 4, "total_bytes": 16,
            "speed": 2, "eta": 6,
        })
        (storage.recording_dir(1) / "source/testembed01.audio.webm").write_bytes(b"fixture")

    fake.return_value.__enter__.return_value.download.side_effect = download
    service = acquisition.AcquisitionService()
    events = []
    source = service.download(
        "https://youtu.be/testembed01", 1,
        lambda percent, **detail: events.append((percent, detail)),
    )
    assert events[0] == (25, dict(downloaded=4, total=16, speed=2, eta_seconds=6))
    assert source.name == "testembed01.audio.webm"
    assert fake.call_args.args[0]["format"] == "bestaudio"
    assert service.download("https://youtu.be/testembed01", 1) == source
    fake.assert_called_once()


def test_stage_video_verification_rejects_over_1080p(monkeypatch, tmp_path):
    import json

    from app.services import acquisition
    from app.services.errors import AcquisitionError

    def probe(*args, **kwargs):
        return json.dumps({"streams": [
            {"codec_type": "video", "codec_name": "h264", "width": 2560, "height": 1440},
            {"codec_type": "audio", "codec_name": "aac"},
        ]}).encode()

    monkeypatch.setattr(acquisition.subprocess, "check_output", probe)
    with pytest.raises(AcquisitionError, match="1080p"):
        acquisition.AcquisitionService._verify_stage_video(tmp_path / "oversized.mp4")
