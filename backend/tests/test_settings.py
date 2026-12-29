from fastapi.testclient import TestClient

from app.main import app
from app.services.separation import SeparationService, load_settings, save_settings


def test_settings_info_persistence_and_validation() -> None:
    with TestClient(app) as client:
        response = client.get("/api/settings")
        assert response.status_code == 200, response.text
        initial = response.json()
        assert initial["model_name"]
        assert initial["device"]
        assert {"yt_dlp", "ffmpeg", "ffprobe", "pytorch", "nextjs"} <= initial["info"].keys()
        assert initial["info"]["ffmpeg"].startswith("ffmpeg version")
        assert initial["info"]["ffprobe"].startswith("ffprobe version")

        original = {"model_name": initial["model_name"], "device": initial["device"]}
        changed_device = "cpu" if original["device"] != "cpu" else "auto"
        try:
            response = client.put(
                "/api/settings",
                json={"model_name": original["model_name"], "device": changed_device},
            )
            assert response.status_code == 200, response.text
            assert response.json()["device"] == changed_device
            assert load_settings()["device"] == changed_device
            assert SeparationService().device == changed_device

            invalid = client.put(
                "/api/settings",
                json={"model_name": original["model_name"], "device": "gpu"},
            )
            assert invalid.status_code == 400, invalid.text
        finally:
            save_settings(**original)
