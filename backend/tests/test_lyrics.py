from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api import lyrics as lyrics_api
from app.database import SessionLocal
from app.main import app
from app.models import Recording
from app.services import youtube_captions
from app.services.errors import YouTubeError
from app.services.lyrics import Cue, LyricsMatch, LyricsTrack, parse_timed_text
from app.services.storage import ensure_recording_dirs
from app.workers import pipeline as pipeline_module
from test_pipeline import FakeSeparation, make_wav, wait_for_job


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


@pytest.mark.parametrize("creator_available", [True, False])
def test_youtube_captions_choose_creator_or_original_auto_track(monkeypatch, creator_available):
    def entry(query):
        return {"ext": "vtt", "url": f"https://www.youtube.com/api/timedtext?{query}"}

    downloader = MagicMock()
    monkeypatch.setattr(youtube_captions, "YoutubeDL", downloader)
    session = downloader.return_value.__enter__.return_value
    session.extract_info.return_value = {
        "subtitles": {"th": [entry("lang=th")]} if creator_available else {},
        "automatic_captions": {
            "en": [entry("lang=th&tlang=en")],
            "th-orig": [entry("lang=th&kind=asr")],
        },
    }
    session.urlopen.return_value = BytesIO(
        "WEBVTT\nKind: captions\nLanguage: th\n\n"
        "00:01.200 --> 00:02.500 align:start position:0%\n<c>ทดสอบ</c> &amp; fixture\n".encode()
    )
    track = youtube_captions._fetch("https://youtu.be/testcaption")
    assert track.language == "th"
    assert track.provider == ("youtube" if creator_available else "youtube-auto")
    assert track.cues[0] == Cue(start_ms=1200, end_ms=2500, text="ทดสอบ & fixture")
    session.extract_info.assert_called_once_with(
        "https://www.youtube.com/watch?v=testcaption", download=False, ie_key="Youtube", process=False,
    )
    session.urlopen.assert_called_once()
    request = session.urlopen.call_args.args[0]
    assert request.url.endswith("lang=th" if creator_available else "lang=th&kind=asr")
    session.download.assert_not_called()


def test_youtube_caption_import_route_preserves_saved_lyrics(monkeypatch):
    fetch = AsyncMock(return_value=None)
    monkeypatch.setattr(lyrics_api, "fetch_youtube_captions", fetch)
    with TestClient(app) as client:
        recording = client.post("/api/recordings", json={
            "title": "Older caption fixture", "source_url": "https://youtu.be/oldcaptions",
        }).json()
        route = f"/api/recordings/{recording['id']}/lyrics"
        assert client.post(route + "/youtube").status_code == 404

        fetch.return_value = LyricsTrack(
            provider="youtube-auto", language="th", cues=[Cue(start_ms=1000, end_ms=2000, text="Fixture")],
        )
        response = client.post(route + "/youtube")
        assert response.status_code == 200, response.text
        assert client.get(route).json() == response.json()
        assert client.post(route + "/youtube").status_code == 409
        assert fetch.await_count == 2


@pytest.mark.parametrize("youtube_available", [True, False])
def test_preparing_youtube_recording_imports_captions_without_overwriting(tmp_path, monkeypatch, youtube_available):
    fetch = AsyncMock(return_value=LyricsTrack(
        provider="youtube", language="en", cues=[Cue(start_ms=100, end_ms=350, text="Caption fixture")],
    ))
    if not youtube_available:
        fetch.side_effect = YouTubeError("Fixture network failure")
    monkeypatch.setattr(pipeline_module, "fetch_youtube_captions", fetch)
    source = tmp_path / "source.wav"
    make_wav(source)
    video_id = "captionsYES" if youtube_available else "captionsERR"
    with TestClient(app) as client:
        monkeypatch.setattr(app.state.job_manager.pipeline, "separation", FakeSeparation())
        recording = client.post("/api/recordings", json={
            "title": "Prepare caption fixture", "source_url": f"https://youtu.be/{video_id}",
            "local_audio_path": str(source),
        }).json()
        route = f"/api/recordings/{recording['id']}"
        job = client.post(route + "/process", json={}).json()
        assert wait_for_job(client, job["id"])["status"] == "completed"
        saved = client.get(route + "/lyrics").json()
        assert saved == (fetch.return_value.model_dump() if youtube_available else None)

        manual = client.put(route + "/lyrics", json={"text": "[00:00.0]Keep my edits"}).json()
        job = client.post(route + "/process", json={}).json()
        assert wait_for_job(client, job["id"])["status"] == "completed"
        assert client.get(route + "/lyrics").json() == manual
        fetch.assert_awaited_once_with(recording["source_url"])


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
        assert source == "fixture samples" and language is None and not vad_filter
        assert kwargs["word_timestamps"] and kwargs["multilingual"]
        return [
            SimpleNamespace(start=1.2, end=2.25, text="  الجرس يدق  ", words=[
                SimpleNamespace(start=1.2, end=1.6, word=" الجرس"),
                SimpleNamespace(start=1.7, end=2.25, word=" يدق"),
            ]),
            SimpleNamespace(start=2.8, end=3.4, text="今日は", words=[
                SimpleNamespace(start=2.8, end=3.12, word="今日"),
                SimpleNamespace(start=3.15, end=3.4, word="は"),
            ]),
            SimpleNamespace(start=3, end=4, text=""),
        ], SimpleNamespace(duration=5, language="ar")

    def model(size, *, device, compute_type, download_root, **kwargs):
        assert size == "small" and device == "cpu" and compute_type == "int8"
        assert download_root == str(tmp_path)
        return SimpleNamespace(transcribe=transcribe)

    monkeypatch.setenv("KARAOKE_WHISPER_DEVICE", "cpu")
    monkeypatch.setitem(sys.modules, "ctranslate2", SimpleNamespace())
    monkeypatch.setattr(asr_runner, "read_vocals", lambda source: "fixture samples")
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=model))
    output = tmp_path / "lyrics.json"
    asr_runner.main("fixture.wav", str(output), str(tmp_path), "")
    assert json.loads(output.read_text()) == {
        "language": "ar",
        "cues": [
            {"start_ms": 1200, "end_ms": 2250, "text": "الجرس يدق", "words": [
                {"start_ms": 1200, "end_ms": 1600, "start_char": 0, "end_char": 5},
                {"start_ms": 1700, "end_ms": 2250, "start_char": 6, "end_char": 9},
            ]},
            {"start_ms": 2800, "end_ms": 3400, "text": "今日は", "words": [
                {"start_ms": 2800, "end_ms": 3120, "start_char": 0, "end_char": 2},
                {"start_ms": 3150, "end_ms": 3400, "start_char": 2, "end_char": 3},
            ]},
        ],
    }


@pytest.mark.parametrize(("target", "device", "compute_type"), [
    ("linux", "cuda", "int8_float16"),
    ("darwin", "mps", "float16"),
])
def test_whisper_prefers_supported_gpu_compute_type(tmp_path, monkeypatch, capsys, target, device, compute_type):
    import sys
    from types import SimpleNamespace

    from app.workers import asr_runner

    monkeypatch.setattr(asr_runner.sys, "platform", target)
    monkeypatch.setattr(asr_runner.platform, "machine", lambda: "arm64")
    monkeypatch.delenv("KARAOKE_WHISPER_DEVICE", raising=False)
    monkeypatch.setitem(sys.modules, "ctranslate2", SimpleNamespace(
        get_cuda_device_count=lambda: 1, get_supported_compute_types=lambda device: {"float16", "int8_float16"},
    ))
    model = MagicMock()
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=model))
    asr_runner.load_model("large-v3", str(tmp_path))
    assert model.call_args.kwargs["device"] == device
    assert model.call_args.kwargs["compute_type"] == compute_type
    assert f"whisper-device:{device}" in capsys.readouterr().out


def test_caption_language_can_replace_a_saved_track(monkeypatch):
    list_tracks = AsyncMock(return_value=[
        {"id": "youtube:th", "language": "th", "automatic": False, "name": "Thai"},
    ])
    fetch = AsyncMock(return_value=LyricsTrack(
        provider="youtube", language="th",
        cues=[Cue(start_ms=100, end_ms=800, text="ตัวอย่าง")],
    ))
    monkeypatch.setattr(lyrics_api, "list_youtube_captions", list_tracks)
    monkeypatch.setattr(lyrics_api, "fetch_youtube_captions", fetch)
    with TestClient(app) as client:
        rec = client.post("/api/recordings", json={
            "title": "Caption chooser", "source_url": "https://youtu.be/lyricsth001",
        }).json()
        route = f"/api/recordings/{rec['id']}/lyrics"
        assert client.get(route + "/youtube").json()[0]["id"] == "youtube:th"
        client.put(route, json={"text": "[00:00.00]Existing cue"})
        assert client.post(route + "/youtube", json={"track": "youtube:th"}).status_code == 409
        assert client.post(route + "/youtube", json={"track": "youtube:th", "replace": True}).json()["language"] == "th"
        fetch.assert_awaited_once_with(rec["source_url"], "youtube:th")


def test_thai_alignment_retains_original_lines_and_marks_missing_words():
    from app.services.lyric_alignment import aligned_track

    track = aligned_track("ฟังเพลง!\nคืนนี้\nเดินทางใหม่", {
        "tiers": {"words": {"entries": [[0.1, 0.4, "ฟัง"], [0.4, 0.8, "เพลง"], [1.0, 2.0, "คืนนี้"]]}},
    }, "th", "thai_mfa")
    assert [(cue.start_ms, cue.end_ms, cue.text) for cue in track.cues] == [
        (100, 800, "ฟังเพลง!"), (1000, 2000, "คืนนี้"),
    ]
    cue = track.cues[0]
    assert [
        (word.start_ms, word.end_ms, cue.text[word.start_char:word.end_char]) for word in cue.words
    ] == [(100, 400, "ฟัง"), (400, 800, "เพลง")]
    assert track.unmatched_lines == ["เดินทางใหม่"]


def test_word_timing_survives_saving_unchanged_cues_with_an_offset():
    from app.services.lyric_alignment import aligned_track
    from app.services.lyrics import save_track

    track = aligned_track("🎤 Cafe\u0301 & lights!", {
        "tiers": {"words": {"entries": [[0.1, 0.4, "café"], [0.45, 0.8, "lights"]]}},
    }, "en", "english_us_arpa")
    with TestClient(app) as client:
        recording = client.post("/api/recordings", json={
            "title": "Word timing fixture", "source_url": "https://youtu.be/lyricsword1",
        }).json()
        recording_id = recording["id"]
        with SessionLocal() as db:
            save_track(db, db.get(Recording, recording_id), track)
        route = f"/api/recordings/{recording_id}/lyrics"
        assert client.patch(route, json={"offset_ms": -200}).status_code == 200
        result = client.put(route, json={"text": (
            "WEBVTT\n\n00:00:00.000 --> 00:00:00.600\n🎤 Cafe\u0301 &amp; lights!\n\n"
            "00:00:01.000 --> 00:00:02.000\nAdded line"
        )})
        assert result.status_code == 200, result.text
        first, second = result.json()["cues"]
        assert first["text"] == "🎤 Cafe\u0301 & lights!"
        assert first["words"] == [
            {"start_ms": 0, "end_ms": 200, "start_char": 2, "end_char": 7},
            {"start_ms": 250, "end_ms": 600, "start_char": 10, "end_char": 16},
        ]
        assert second["words"] == []
        assert client.get(route).json()["cues"][0] == first


def test_lyrics_engine_options_and_cloud_upload_opt_in(monkeypatch):
    monkeypatch.setenv("KARAOKE_AUDIOSHAKE_API_KEY", "private-test-key")
    monkeypatch.setattr(lyrics_api, "qwen_interpreter", lambda: None)
    with TestClient(app) as client:
        options = client.get("/api/recordings/lyrics/options")
        assert options.status_code == 200
        assert options.json()["audioshake"] and not options.json()["qwen"]
        assert "private-test-key" not in options.text
        rec = client.post("/api/recordings", json={
            "title": "Cloud opt-in fixture", "source_url": "https://youtu.be/cloudsong01",
        }).json()
        recording_id = rec["id"]
        stem = ensure_recording_dirs(recording_id) / "vocals/fixture.wav"
        make_wav(stem)
        with SessionLocal() as db:
            db.get(Recording, recording_id).vocals_path = str(stem)
            db.commit()
        url = f"/api/recordings/{recording_id}/lyrics/transcribe"
        assert client.post(url, json={"engine": "audioshake"}).status_code == 422
        assert client.post(url, json={"engine": "qwen"}).status_code == 503
        assert client.post(url, json={"engine": "mfa"}).status_code == 422
        assert client.post(url, json={"engine": "audioshake", "allow_cloud": True},
                           headers={"Origin": "https://outside.invalid"}).status_code == 403
        provider = AsyncMock(return_value=LyricsTrack(
            provider="audioshake", cues=[Cue(start_ms=0, end_ms=400, text="Fixture")],
        ))
        monkeypatch.setattr(pipeline_module, "cloud_captions", provider)
        job = client.post(url, json={"engine": "audioshake", "allow_cloud": True, "text": "Fixture"}).json()
        assert wait_for_job(client, job["id"])["status"] == "completed"
        assert provider.call_args.args[:3] == (stem, "Fixture", None)
        assert client.get(f"/api/recordings/{recording_id}/lyrics").json()["provider"] == "audioshake"

def test_alignment_model_picker_queues_the_exact_preset(monkeypatch):
    from app.models import ProcessingJob
    from app.services.lyric_alignment import aligned_track

    monkeypatch.setattr(lyrics_api, "mfa_command", lambda: ["fixture"])
    with TestClient(app) as client:
        response = client.get("/api/recordings/lyrics/options")
        available = {item["id"]: item for item in response.json()["mfa_models"]}
        assert available["english_uk_mfa"]["language"] == "en"
        assert available["thai_mfa"]["language"] == "th"
        rec = client.post("/api/recordings", json={
            "title": "Model picker fixture", "source_url": "https://youtu.be/modelpick01",
        }).json()
        recording_id = rec["id"]
        stem = ensure_recording_dirs(recording_id) / "vocals/fixture.wav"
        make_wav(stem)
        with SessionLocal() as db:
            db.get(Recording, recording_id).vocals_path = str(stem)
            db.commit()
        route = f"/api/recordings/{recording_id}/lyrics"
        params = {"engine": "mfa", "text": "A sample line"}
        assert client.post(route + "/transcribe", json=params).status_code == 422
        assert client.post(route + "/transcribe", json={
            **params, "alignment_model": "unlisted_model",
        }).status_code == 422
        runner = AsyncMock(return_value=aligned_track(params["text"], {
            "tiers": {"words": {"entries": [[0.0, 0.1, "A"], [0.1, 0.2, "sample"], [0.2, 0.3, "line"]]}},
        }, "en", "english_uk_mfa"))
        monkeypatch.setattr(app.state.job_manager.pipeline.transcriber, "run", runner)
        job = client.post(route + "/transcribe", json={
            **params, "alignment_model": "english_uk_mfa",
        })
        assert job.status_code == 202, job.text
        job_id = job.json()["id"]
        assert wait_for_job(client, job_id)["status"] == "completed"
        assert runner.call_args.args[1] == "en"
        assert runner.call_args.kwargs["alignment_model"] == "english_uk_mfa"
        assert client.get(route).json()["alignment_model"] == "english_uk_mfa"
        with SessionLocal() as db:
            assert db.get(ProcessingJob, job_id).alignment_model == "english_uk_mfa"

        auto = {**params, "alignment_model": "auto", "replace": True, "language": "en"}
        monkeypatch.setattr(lyrics_api, "asr_interpreter", lambda: None)
        assert client.post(route + "/transcribe", json=auto).status_code == 503
        monkeypatch.setattr(lyrics_api, "asr_interpreter", lambda: "fixture")
        runner.return_value = LyricsTrack(
            provider="mfa", cues=[Cue(start_ms=0, end_ms=300, text=params["text"])],
            alignment_model="auto", language="mul", alignment_models_used=["english_us_arpa", "thai_mfa"],
        )
        job = client.post(route + "/transcribe", json=auto)
        assert job.status_code == 202, job.text
        assert wait_for_job(client, job.json()["id"])["status"] == "completed"
        assert runner.call_args.args[1] is None
        assert runner.call_args.kwargs["alignment_model"] == "auto"
        assert client.get(route).json()["alignment_models_used"] == ["english_us_arpa", "thai_mfa"]

        monkeypatch.setattr(lyrics_api, "mfa_command", lambda: None)
        runner.return_value = LyricsTrack(
            provider="mfa", cues=[Cue(start_ms=0, end_ms=300, text=params["text"])],
            alignment_model="fast", estimated_cue_count=1,
        )
        job = client.post(route + "/transcribe", json={**auto, "alignment_model": "fast"})
        assert job.status_code == 202, job.text
        assert wait_for_job(client, job.json()["id"])["status"] == "completed"
        assert runner.call_args.kwargs["alignment_model"] == "fast"
        assert client.get(route).json()["estimated_cue_count"] == 1


def test_alignment_lookup_ranks_plain_lyrics_and_unwraps_timed_fallback(monkeypatch):
    from app.services import lyrics as lyrics_service

    metadata = {"trackName": "Lantern fixture", "artistName": "Fixture Artist"}
    fetch = AsyncMock(return_value=[
        {**metadata, "id": 81, "duration": 12,
         "syncedLyrics": "[00:01.00][00:05.00]Sample refrain\n[00:03.00]Sample verse"},
        {**metadata, "id": 82, "duration": 7, "albumName": "Fixture session",
         "plainLyrics": "The sample starts here.\nA second example line.",
         "syncedLyrics": "[00:01.00]Text from a different cut"},
        {**metadata, "id": 83, "duration": 7, "instrumental": True, "plainLyrics": "Ignore this"},
        {**metadata, "id": 84, "duration": 7, "plainLyrics": "x" * 2001},
    ])
    monkeypatch.setattr(lyrics_service, "_fetch_lyric_matches", fetch)
    with TestClient(app) as client:
        recording = client.post("/api/recordings", json={
            "title": "Lantern fixture", "source_url": "https://youtu.be/lyricsRef01", "duration": 7,
        }).json()
        root = f"/api/recordings/{recording['id']}/lyrics"
        saved = client.put(root, json={"text": "[00:00.00]Keep the current subtitles"}).json()
        response = client.get(root + "/reference", params={"title": " Lantern fixture ", "artist": "Fixture Artist"})
        assert response.status_code == 200, response.text
        first, second = response.json()
        assert first["id"] == 82 and first["album"] == "Fixture session"
        assert first["text"] == "The sample starts here.\nA second example line."
        assert first["attribution"] == "LRCLIB"
        assert second["id"] == 81
        assert second["text"] == "Sample refrain\nSample verse\nSample refrain"
        assert client.get(root).json() == saved
        fetch.assert_awaited_once_with("Lantern fixture", "Fixture Artist")
