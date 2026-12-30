import asyncio
import json
import subprocess
import time
import wave
from pathlib import Path

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import ProcessingJob, Recording
from app.services.errors import AcquisitionError, CancellationRequested, SeparationError
from app.services.separation import _InferenceProgressStream
from app.workers.pipeline import RecordingPipeline


def make_wav(path: Path, channels: int = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as output:
        output.setnchannels(channels)
        output.setsampwidth(2)
        output.setframerate(44100)
        output.writeframes(b"\x00\x00" * channels * 2205)


class FakeSeparation:
    model_name = "mock-kim"
    model_version = "test"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    async def separate(
        self, input_folder: Path, store_dir: Path, on_progress=None
    ) -> list[dict[str, str]]:
        if self.fail:
            raise SeparationError("mock separation failure")
        if on_progress is not None:
            on_progress({"phase": "loading_model", "percent": 0, "chunk": 0, "total_chunks": None, "eta_seconds": None})
            on_progress({"phase": "inferring", "percent": 50, "chunk": 1, "total_chunks": 2, "eta_seconds": 12.0})
        manifest = []
        for name in ("vocals", "instrumental"):
            path = store_dir / f"mixture_{name}.wav"
            make_wav(path, channels=2)
            manifest.append({"output_id": name, "output_path": str(path)})
        return manifest

    async def close(self) -> None:
        pass


class FailedAcquisition:
    def download(self, *args: object) -> Path:
        raise AcquisitionError("mock download failure")


class BlockingPipeline:
    async def run(self, job_id: int, recording_id: int, update, should_cancel) -> None:
        update(job_id, status="running", current_stage="separating_vocals", progress=50)
        while not should_cancel():
            await asyncio.sleep(0.01)
        raise CancellationRequested("cancelled")

    async def close(self) -> None:
        pass


def wait_for_job(client: TestClient, job_id: int) -> dict:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in {"completed", "failed", "cancelled"}:
            return job
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} did not finish: {job}")


def create_local_recording(client: TestClient, source: Path, title: str) -> dict:
    response = client.post(
        "/api/recordings",
        json={"title": title, "artist": "Test artist", "local_audio_path": str(source)},
    )
    assert response.status_code == 201, response.text
    return response.json()


def make_video(path: Path) -> None:
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=black:s=16x16:d=0.1",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
            "-t", "0.1", "-c:v", "mpeg4", "-c:a", "aac", str(path),
        ],
        check=True,
    )


def test_video_endpoint_requires_a_video_stream(tmp_path: Path) -> None:
    video = tmp_path / "source.mp4"
    make_video(video)
    audio = tmp_path / "source.wav"
    make_wav(audio)
    with TestClient(app) as client:
        video_recording = create_local_recording(client, video, "Video fixture")
        response = client.get(f"/api/recordings/{video_recording['id']}/video")
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("video/")
        audio_recording = create_local_recording(client, audio, "Audio fixture")
        assert client.get(f"/api/recordings/{audio_recording['id']}/video").status_code == 404


def test_successful_pipeline_with_mocked_separation(tmp_path: Path) -> None:
    source = tmp_path / "source.wav"
    make_wav(source)
    with TestClient(app) as client:
        recording = create_local_recording(client, source, "Fixture song")
        manager = app.state.job_manager
        original = manager.pipeline
        pipeline = RecordingPipeline()
        pipeline.separation = FakeSeparation()
        manager.pipeline = pipeline
        try:
            response = client.post(f"/api/recordings/{recording['id']}/process", json={})
            assert response.status_code == 202, response.text
            job = wait_for_job(client, response.json()["id"])
            assert job["status"] == "completed", job
            saved = client.get(f"/api/recordings/{recording['id']}").json()
            assert Path(saved["normalized_path"]).is_file()
            assert Path(saved["vocals_path"]).is_file()
            assert Path(saved["instrumental_path"]).is_file()
            metadata_path = Path(saved["vocals_path"]).parents[1] / "metadata.json"
            metadata = json.loads(metadata_path.read_text())
            assert metadata["vocals"] == "/".join(Path(saved["vocals_path"]).parts[-4:])
            assert metadata["model_name"] == "mock-kim"
            for stem in ("normalized", "vocals", "instrumental"):
                audio = client.get(f"/api/recordings/{recording['id']}/audio/{stem}")
                assert audio.status_code == 200, audio.text
                assert audio.headers["content-type"].startswith("audio/wav")
                assert audio.content == Path(saved[f"{stem}_path"]).read_bytes()
            assert client.get(f"/api/recordings/{recording['id']}/audio/source").status_code == 422
            with SessionLocal() as db:
                stored = db.get(Recording, recording["id"])
                stored.vocals_path = str(source)
                db.commit()
            assert client.get(f"/api/recordings/{recording['id']}/audio/vocals").status_code == 404
        finally:
            manager.pipeline = original


def test_failed_separation_and_retry(tmp_path: Path) -> None:
    source = tmp_path / "source.wav"
    make_wav(source)
    with TestClient(app) as client:
        recording = create_local_recording(client, source, "Retry song")
        manager = app.state.job_manager
        original = manager.pipeline
        failed_pipeline = RecordingPipeline()
        failed_pipeline.separation = FakeSeparation(fail=True)
        manager.pipeline = failed_pipeline
        try:
            response = client.post(f"/api/recordings/{recording['id']}/process", json={})
            job_id = response.json()["id"]
            failed = wait_for_job(client, job_id)
            assert failed["status"] == "failed"
            assert "mock separation failure" in failed["error_message"]

            retry_pipeline = RecordingPipeline()
            retry_pipeline.separation = FakeSeparation()
            manager.pipeline = retry_pipeline
            retried = client.post(f"/api/jobs/{job_id}/retry")
            assert retried.status_code == 200, retried.text
            completed = wait_for_job(client, job_id)
            assert completed["status"] == "completed"
        finally:
            manager.pipeline = original


def test_failed_download_is_reported_without_network(tmp_path: Path) -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/recordings",
            json={"title": "Download failure", "source_url": "https://youtu.be/dQw4w9WgXcQ"},
        )
        assert response.status_code == 201, response.text
        recording = response.json()
        manager = app.state.job_manager
        original = manager.pipeline
        pipeline = RecordingPipeline()
        pipeline.acquisition = FailedAcquisition()
        manager.pipeline = pipeline
        try:
            processed = client.post(
                f"/api/recordings/{recording['id']}/process", json={"allow_download": True}
            )
            failed = wait_for_job(client, processed.json()["id"])
            assert failed["status"] == "failed"
            assert "mock download failure" in failed["error_message"]
        finally:
            manager.pipeline = original


def test_cancellation(tmp_path: Path) -> None:
    source = tmp_path / "source.wav"
    make_wav(source)
    with TestClient(app) as client:
        recording = create_local_recording(client, source, "Cancel song")
        manager = app.state.job_manager
        original = manager.pipeline
        manager.pipeline = BlockingPipeline()
        try:
            response = client.post(f"/api/recordings/{recording['id']}/process", json={})
            job_id = response.json()["id"]
            deadline = time.monotonic() + 2
            while client.get(f"/api/jobs/{job_id}").json()["status"] != "running":
                assert time.monotonic() < deadline
                time.sleep(0.02)
            cancelled = client.post(f"/api/jobs/{job_id}/cancel")
            assert cancelled.status_code == 200
            assert cancelled.json()["status"] == "cancelled"
            assert cancelled.json()["cancel_requested"] is True
        finally:
            manager.pipeline = original


def test_clear_finished_jobs_preserves_active_jobs_and_recordings(tmp_path: Path) -> None:
    source = tmp_path / "source.wav"
    make_wav(source)
    with TestClient(app) as client:
        recording = create_local_recording(client, source, "Clear jobs fixture")
        with SessionLocal() as db:
            finished = ProcessingJob(
                recording_id=recording["id"],
                status="completed",
                current_stage="completed",
                progress=100,
            )
            active = ProcessingJob(
                recording_id=recording["id"],
                status="pending",
                current_stage="queued",
                progress=0,
            )
            db.add_all([finished, active])
            db.commit()
            finished_id = finished.id
            active_id = active.id

        assert client.delete("/api/jobs/finished").status_code == 422
        response = client.delete("/api/jobs/finished?confirm=true")
        assert response.status_code == 200, response.text
        assert response.json()["cleared"] >= 1
        assert client.get(f"/api/jobs/{finished_id}").status_code == 404
        assert client.get(f"/api/jobs/{active_id}").status_code == 200
        assert client.get(f"/api/recordings/{recording['id']}").status_code == 200

        with SessionLocal() as db:
            active_job = db.get(ProcessingJob, active_id)
            if active_job is not None:
                db.delete(active_job)
                db.commit()


def test_inference_progress_stream_parses_chunk_eta(tmp_path: Path) -> None:
    progress_file = tmp_path / "progress.json"
    stream = _InferenceProgressStream(None, progress_file, total_chunks=4)
    stream.write("Estimated total processing time for this track: 40.00 seconds\n")
    first = json.loads(progress_file.read_text(encoding="utf-8"))
    assert first["phase"] == "inferring"
    assert first["chunk"] == 1
    assert first["total_chunks"] == 4
    assert first["eta_seconds"] == 30.0
    assert first["percent"] == 24

    stream.write("\rEstimated time remaining: 20.00 seconds\r")
    second = json.loads(progress_file.read_text(encoding="utf-8"))
    assert second["chunk"] == 2
    assert second["total_chunks"] == 4
    assert second["eta_seconds"] == 20.0
    assert second["percent"] == 48


def test_delete_single_and_all_recordings(tmp_path: Path) -> None:
    source_a = tmp_path / "a.wav"
    source_b = tmp_path / "b.wav"
    make_wav(source_a)
    make_wav(source_b)
    with TestClient(app) as client:
        rec_a = create_local_recording(client, source_a, "Delete A")
        rec_b = create_local_recording(client, source_b, "Delete B")

        assert client.delete(f"/api/recordings/{rec_a['id']}").status_code == 422
        assert client.delete(f"/api/recordings/{rec_a['id']}?confirm=false").status_code == 400

        with SessionLocal() as db:
            active_job = ProcessingJob(
                recording_id=rec_a["id"], status="running", current_stage="separating_vocals", progress=55
            )
            db.add(active_job)
            db.commit()
            active_job_id = active_job.id

        assert client.delete(f"/api/recordings/{rec_a['id']}?confirm=true").status_code == 409
        assert client.delete("/api/recordings?confirm=true").status_code == 409

        with SessionLocal() as db:
            job = db.get(ProcessingJob, active_job_id)
            job.status = "completed"
            job.current_stage = "completed"
            job.progress = 100
            db.commit()

        deleted = client.delete(f"/api/recordings/{rec_a['id']}?confirm=true")
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["deleted"] == rec_a["id"]
        assert client.get(f"/api/recordings/{rec_a['id']}").status_code == 404
        assert client.get(f"/api/jobs/{active_job_id}").status_code == 404
        assert source_a.is_file()

        assert client.delete("/api/recordings?confirm=false").status_code == 400
        cleared = client.delete("/api/recordings?confirm=true")
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["cleared"] >= 1
        assert client.get("/api/recordings").json() == []
        assert source_b.is_file()


def test_download_stage_video_for_ready_recording_reuses_stems(tmp_path, monkeypatch):
    import shutil
    from unittest.mock import AsyncMock, MagicMock

    import yt_dlp

    from app.services.storage import ensure_recording_dirs

    sample = tmp_path / "fixture.mp4"
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=black:s=16x16:d=0.1",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
            "-t", "0.1", "-c:v", "libx264", "-c:a", "aac", str(sample),
        ],
        check=True,
    )
    downloader = MagicMock()
    monkeypatch.setattr(yt_dlp, "YoutubeDL", downloader)
    monkeypatch.setattr("app.workers.pipeline.fetch_youtube_captions", AsyncMock(return_value=None))

    def download(urls):
        assert urls == ["https://www.youtube.com/watch?v=testvideo01"]
        options = downloader.call_args.args[0]
        assert all("[height<=1080]" in choice for choice in options["format"].split("/"))
        assert options["merge_output_format"] == "mp4"
        path = options["outtmpl"].replace("%(id)s", "testvideo01").replace("%(ext)s", "mp4")
        shutil.copyfile(sample, path)

    downloader.return_value.__enter__.return_value.download.side_effect = download
    with TestClient(app) as client:
        pipeline = app.state.job_manager.pipeline
        pipeline.separation = FakeSeparation(fail=True)
        recording_id = client.post("/api/recordings", json={
            "title": "Stage video fixture", "source_url": "https://youtu.be/testvideo01",
        }).json()["id"]
        root = ensure_recording_dirs(recording_id)
        with SessionLocal() as db:
            recording = db.get(Recording, recording_id)
            recording.local_audio_path = str(root / "source/testvideo01.audio.wav")
            recording.normalized_path = str(root / "normalized/ready.wav")
            recording.vocals_path = str(root / "vocals/ready.wav")
            recording.instrumental_path = str(root / "instrumentals/ready.wav")
            for path in (recording.local_audio_path, recording.normalized_path,
                         recording.vocals_path, recording.instrumental_path):
                make_wav(Path(path), channels=2)
            db.commit()
        route = f"/api/recordings/{recording_id}"
        assert client.post(route + "/process", json={"download_video": True}).status_code == 400
        response = client.post(route + "/process", json={
            "allow_download": True, "download_video": True,
        })
        assert response.status_code == 202
        job = wait_for_job(client, response.json()["id"])
        assert job["status"] == "completed", job
        result = client.get(route).json()
        assert Path(result["vocals_path"]).name == "ready.wav"
        video = client.get(route + "/video", headers={"Range": "bytes=0-15"})
        assert video.status_code == 206
        assert video.content == sample.read_bytes()[:16]
        downloader.assert_called_once()
