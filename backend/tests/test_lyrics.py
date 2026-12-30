from pathlib import Path
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.api import lyrics as lyrics_api
from app.database import SessionLocal
from app.main import app
from app.models import Recording
from app.services.lyrics import Cue, LyricsMatch, LyricsTrack, parse_timed_text
from app.services.storage import ensure_recording_dirs
from test_pipeline import make_wav, wait_for_job


def test_lrc_multiple_timestamps_offset_and_clear():
    cues = parse_timed_text(
        "[ar:Fixture]\n[offset:+250]\n[00:01.00][00:04.00]Round and round\n"
        "[00:02.00]\n[00:05.60]The final line",
        7,
    )
    assert [(cue.start_ms, cue.end_ms) for cue in cues] == [
        (1250, 2250), (4250, 5850), (5850, 7000),
    ]


def test_save_search_adjust_and_export_lyrics(monkeypatch):
    lookup = AsyncMock(return_value=[LyricsMatch(
        id=10, trackName="Clock test", artistName="Fixture",
        duration=6, syncedLyrics="[00:01.50]A clock ticks\n[00:04.00]The bell rings",
    )])
    monkeypatch.setattr(lyrics_api, "search_lyrics", lookup)
    with TestClient(app) as client:
        recording = client.post("/api/recordings", json={
            "title": "Clock test", "source_url": "https://youtu.be/testlyrics1", "duration": 6,
        }).json()
        route = f"/api/recordings/{recording['id']}"
        assert client.get(route + "/lyrics").json() is None
        result = client.get(route + "/lyrics/search", params={"title": "Clock test", "artist": "Fixture"})
        assert result.json()[0]["id"] == 10
        lookup.assert_awaited_once_with("Clock test", "Fixture", 6)
        assert client.put(route + "/lyrics", json={"text": "Untimed"}).status_code == 422

        timed = "1\n00:00:01,500 --> 00:00:03,000\nThe clock &amp; bell"
        response = client.put(route + "/lyrics", json={"text": timed})
        assert response.status_code == 200, response.text
        assert response.json()["cues"][0]["text"] == "The clock & bell"
        assert client.patch(route + "/lyrics", json={"offset_ms": 250}).json()["offset_ms"] == 250
        assert client.get(route + "/lyrics").json()["offset_ms"] == 250
        response = client.get(route + "/subtitles.vtt")
        assert response.text == "WEBVTT\n\n00:00:01.750 --> 00:00:03.250\nThe clock &amp; bell\n"
        assert response.headers["content-type"].startswith("text/vtt")
        assert client.delete(route, params={"confirm": True}).status_code == 200
        assert client.get(route + "/lyrics").status_code == 404


def test_transcription_jobs_publish_only_on_success(monkeypatch):
    monkeypatch.setattr(lyrics_api, "asr_interpreter", lambda: "fixture-python")
    with TestClient(app) as client:
        recording = client.post("/api/recordings", json={
            "title": "Spoken fixture", "source_url": "https://youtu.be/lyricsASR01",
        }).json()
        recording_id = recording["id"]
        lyrics = f"/api/recordings/{recording_id}/lyrics"
        endpoint = lyrics + "/transcribe"
        assert client.post(endpoint, json={}).status_code == 409
        stem = ensure_recording_dirs(recording_id) / "vocals/fixture.wav"
        make_wav(stem)
        with SessionLocal() as db:
            db.get(Recording, recording_id).vocals_path = str(stem)
            db.commit()

        assert client.put(lyrics, json={"text": "[00:00.0]Keep this until done"}).status_code == 200
        assert client.post(endpoint, json={}).status_code == 409
        pipeline = app.state.job_manager.pipeline

        async def fail(*args):
            raise ValueError("Fixture failure")

        monkeypatch.setattr(pipeline.transcriber, "run", fail)
        job = client.post(endpoint, json={"replace": True}).json()
        assert job["kind"] == "transcription"
        assert wait_for_job(client, job["id"])["status"] == "failed"
        assert client.get(lyrics).json()["cues"][0]["text"] == "Keep this until done"

        async def transcribe(path: Path, language, progress, should_cancel):
            assert path == stem and language == "th" and not should_cancel()
            progress(54)
            return LyricsTrack(
                provider="faster-whisper",
                language="th",
                cues=[Cue(start_ms=0, end_ms=300, text="ทดสอบคำบรรยาย")],
            )

        monkeypatch.setattr(pipeline.transcriber, "run", transcribe)
        job = client.post(endpoint, json={"replace": True, "language": "th"}).json()
        assert wait_for_job(client, job["id"])["status"] == "completed"
        saved = client.get(lyrics).json()
        assert saved["provider"] == "faster-whisper"
        assert saved["cues"][0]["text"] == "ทดสอบคำบรรยาย"


def test_asr_runner_converts_segments_to_timed_cues(tmp_path, monkeypatch):
    import json
    import sys
    from types import SimpleNamespace

    from app.workers import asr_runner

    def transcribe(source, *, language, vad_filter, **kwargs):
        assert source == "fixture.wav" and language is None and not vad_filter
        return [
            SimpleNamespace(start=1.2, end=2.25, text="  The bell rings  "),
            SimpleNamespace(start=3, end=4, text=""),
        ], SimpleNamespace(duration=5, language="en")

    def model(size, *, device, compute_type, download_root, **kwargs):
        assert size == "small" and device == "cpu" and compute_type == "int8"
        assert download_root == str(tmp_path)
        return SimpleNamespace(transcribe=transcribe)

    monkeypatch.setenv("HF_HUB_DISABLE_TELEMETRY", "1")
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=model))
    output = tmp_path / "lyrics.json"
    asr_runner.main("fixture.wav", str(output), str(tmp_path), "")
    assert json.loads(output.read_text()) == {
        "language": "en",
        "cues": [{"start_ms": 1200, "end_ms": 2250, "text": "The bell rings"}],
    }
