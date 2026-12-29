import time

from fastapi.testclient import TestClient

from app.main import app


def test_health_and_persistent_job_queue() -> None:
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["database"] == "connected"

        invalid = client.post("/api/jobs", json={"recording_id": 999})
        assert invalid.status_code == 404

        created = client.post("/api/jobs", json={})
        assert created.status_code == 202
        job_id = created.json()["id"]

        with client.websocket_connect(f"/api/jobs/{job_id}/progress") as socket:
            assert socket.receive_json()["id"] == job_id

        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            job = client.get(f"/api/jobs/{job_id}").json()
            if job["status"] == "completed":
                break
            time.sleep(0.05)
        assert job["status"] == "completed"
        assert job["progress"] == 100
        assert client.get("/api/jobs").json()[0]["id"] == job_id
