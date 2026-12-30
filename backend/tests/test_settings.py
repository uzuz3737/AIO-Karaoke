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

        original = {k: initial[k] for k in ("engine", "method", "model_name", "device")}
        changed_device = "cpu" if original["device"] != "cpu" else "auto"
        try:
            response = client.put(
                "/api/settings",
                json={**original, "device": changed_device},
            )
            assert response.status_code == 200, response.text
            assert response.json()["device"] == changed_device
            assert load_settings()["device"] == changed_device
            assert SeparationService().device == changed_device

            invalid = client.put(
                "/api/settings",
                json={**original, "device": "gpu"},
            )
            assert invalid.status_code == 400, invalid.text
        finally:
            save_settings(**original)


def test_default_uvr_and_saved_melband(tmp_path, monkeypatch):
    from app.services import separation

    path = tmp_path / "settings.json"
    monkeypatch.setattr(separation, "SETTINGS_PATH", path)
    for name in ("MELBAND_MODEL", "MELBAND_DEVICE"):
        monkeypatch.delenv(name, raising=False)
    assert load_settings() == dict(
        engine="uvr6", method="mdx", device="auto", model_name="UVR-MDX-NET Inst HQ 5"
    )
    save_settings("melband-roformer-kim-vocals", "cpu", "native")
    assert load_settings()["engine"] == "native"
    path.write_text('{"model_name":"older-model","device":"cpu"}')
    assert load_settings()["engine"] == "native"
