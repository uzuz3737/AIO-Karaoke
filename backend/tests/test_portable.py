import asyncio
import json
import sqlite3
import sys

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal, engine, initialize_database
from app.database.portable import MediaPath
from app.main import app
from app.models import Recording, Song
from app.services import separation, uvr
from app.services.errors import CancellationRequested, SeparationError
from app.services.storage import STORAGE_DIR, ensure_recording_dirs


def test_windows_path_migration_and_backup():
    initialize_database()
    with SessionLocal() as db:
        song = Song(title="ย้าย")
        db.add(song)
        db.flush()
        row = Recording(song_id=song.id)
        db.add(row)
        db.commit()
        rid = row.id
    root = ensure_recording_dirs(rid)
    dest = root / "vocals" / "song.wav"
    dest.write_bytes(b"test")
    original = rf"D:\old storage\recordings\{rid}\vocals\song.wav"
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE recordings SET vocals_path=? WHERE id=?", (original, rid))
    meta = root / "metadata.json"
    meta.write_text(json.dumps({"vocals": original}), encoding="utf-8")
    before = set((STORAGE_DIR / "backups").glob("*/karaoke.db"))
    initialize_database()
    initialize_database()
    (backup,) = set((STORAGE_DIR / "backups").glob("*/karaoke.db")) - before
    with sqlite3.connect(backup) as db:
        assert (
            db.execute("SELECT vocals_path FROM recordings WHERE id=?", (rid,)).fetchone()[0]
            == original
        )
    assert json.loads(meta.read_text())["vocals"] == dest.relative_to(STORAGE_DIR).as_posix()
    with SessionLocal() as db:
        assert db.get(Recording, rid).vocals_path == str(dest)
    with pytest.raises(ValueError):
        MediaPath().process_result_value("recordings/../../secret", None)


def test_playback_revision_and_validation():
    with TestClient(app) as c:
        s = c.get("/api/playback").json()
        song = dict(id=4, created="stamp", singer="A")
        s.update(queue=[song, song], favorites=[song], playlists=[dict(name="Weekend", songs=[song])])
        saved = c.put("/api/playback", json=s)
        assert saved.json()["favorites"] == [song]
        assert saved.status_code == 200
        assert c.put("/api/playback", json=s).status_code == 409
        assert c.put("/api/playback", json={**s, "countdown": -1}).status_code == 422
        assert "ram" in c.get("/api/settings/resources").json()
    with TestClient(app) as c:
        assert c.get("/api/playback").json() == saved.json()


def test_uvr_cli_and_live_reconfiguration(tmp_path, monkeypatch):
    monkeypatch.setattr(separation, "SETTINGS_PATH", tmp_path / "settings.json")
    binary = tmp_path / "fake cli.py"
    binary.write_text(
        """
import sys
from pathlib import Path
args=sys.argv[1:]
assert args[:5]==['separate','--method','mdx','--model','Model With Spaces']
assert '--cpu' in args and '--defaults' in args
dest=Path(args[args.index('--output')+1])
for stem in ('Vocals','Instrumental'):
    (dest/f'1_mixture_({stem}).wav').write_bytes(b'fixture')
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(uvr, "command", lambda: [sys.executable, str(binary)])
    service = separation.SeparationService()
    separation.save_settings("Model With Spaces", "cpu", "uvr6")
    with pytest.raises(ValueError):
        separation.save_settings("Model", "cuda:0", "uvr6")
    progress = []
    manifest = asyncio.run(service.separate(tmp_path, tmp_path, progress.append))
    assert service.engine == "uvr6"
    assert progress[0]["percent"] is None
    assert {s["output_id"] for s in manifest} == {"vocals", "instrumental"}
    binary.write_text("raise SystemExit(3)", encoding="utf-8")
    with pytest.raises(SeparationError, match="exited with 3"):
        asyncio.run(service.separate(tmp_path, tmp_path))


def test_uvr_cancel(tmp_path, monkeypatch):
    monkeypatch.setattr(
        uvr, "command", lambda: [sys.executable, "-c", "import time;time.sleep(60)"]
    )

    async def run():
        worker = uvr.UVR()
        task = asyncio.create_task(
            worker.separate(tmp_path / "input.wav", tmp_path, "Model", "cpu", "mdx", None)
        )
        while worker.process is None and not task.done():
            await asyncio.sleep(0.01)
        await worker.cancel()
        with pytest.raises(CancellationRequested):
            await task

    asyncio.run(asyncio.wait_for(run(), 10))


def test_idle_worker_release():
    class Executor:
        closed = False

        def shutdown(self, wait, cancel_futures):
            self.closed = not wait and cancel_futures

    service = separation.SeparationService()
    executor = Executor()
    service._executor = executor
    service._expire()
    assert executor.closed and service._executor is None


def test_parallel_preparation_has_one_inference_owner(monkeypatch):
    from app.workers.pipeline import RecordingPipeline
    from app.workers.jobs import JobManager
    import time
    import wave
    from threading import Event

    monkeypatch.setenv("KARAOKE_PIPELINE_SLOTS", "2")
    running = Event()
    release = Event()
    aborted = []

    class Controlled:
        model_name = "test"
        model_version = "1"

        async def separate(self, *args, **kwargs):
            running.set()
            while not release.is_set():
                await asyncio.sleep(0.02)
            raise SeparationError("done")

        async def cancel_active(self):
            aborted.append(True)

        async def close(self):
            pass

    pipeline = RecordingPipeline()
    pipeline.separation = Controlled()
    monkeypatch.setattr("app.main.JobManager", lambda: JobManager(pipeline))
    with TestClient(app) as client:

        def enqueue(i):
            source = STORAGE_DIR / f"overlap{i}.wav"
            with wave.open(str(source), "wb") as stream:
                stream.setparams((2, 2, 44100, 0, "NONE", "NONE"))
                stream.writeframes(bytes(44100))
            rid = client.post(
                "/api/recordings", json={"title": str(i), "local_audio_path": str(source)}
            ).json()["id"]
            return client.post("/api/jobs", json={"recording_id": rid}).json()["id"]

        try:
            first = enqueue(1)
            assert running.wait(5)
            second = enqueue(2)
            deadline = time.monotonic() + 5
            while client.get(f"/api/jobs/{second}").json()["current_stage"] != "waiting_for_model":
                assert time.monotonic() < deadline
                time.sleep(0.05)
            assert client.post(f"/api/jobs/{second}/cancel").is_success
            assert not aborted
            assert client.post(f"/api/jobs/{first}/cancel").is_success
            assert aborted == [True]
        finally:
            release.set()
