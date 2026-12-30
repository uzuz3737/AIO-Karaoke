import hashlib
import io

import pytest

from app.services import model_catalog as catalog


def test_verified_local_model(tmp_path, monkeypatch):
    data = b"fixture"
    monkeypatch.setattr(catalog, "FOLDER", tmp_path)
    monkeypatch.setitem(catalog.MODELS, "hq4", {
        "url": "https://example.invalid/song.onnx",
        "sha256": hashlib.sha256(data).hexdigest(),
    })
    monkeypatch.setattr(catalog.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(data))
    assert catalog.catalog()["models"][1]["state"] == "missing"
    catalog.install("hq4")
    assert catalog.catalog()["models"][1]["state"] == "verified"
    with pytest.raises(FileExistsError):
        catalog.install("hq4")
    catalog.target("hq4").unlink()
    monkeypatch.setattr(catalog.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(b"partial"))
    with pytest.raises(ValueError):
        catalog.install("hq4")
    assert not catalog.target("hq4").exists()


def test_model_api_rejects_external_or_unknown(monkeypatch):
    from fastapi import HTTPException
    from app.api.settings import install_model

    monkeypatch.setattr(catalog, "managed", lambda: False)
    for key, expected in [("hq5", 409), ("other", 404)]:
        with pytest.raises(HTTPException) as exc:
            install_model(key)
        assert exc.value.status_code == expected


def test_managed_catalog_uses_cuda_interpreter(tmp_path, monkeypatch):
    from app.services import uvr

    monkeypatch.setattr(uvr, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(catalog, "FOLDER", tmp_path / "models/uvr6")
    for name in ("UVR_PYTHON", "UVR_CLI", "UVR_MODELS_DIR"):
        monkeypatch.delenv(name, raising=False)
    cpu, cuda = uvr.managed_interpreters()
    for python in (cpu, cuda):
        python.parent.mkdir(parents=True)
        python.touch()

    assert uvr.command()[0] == str(cpu)
    (cuda.parents[1] / ".ready").touch()
    assert uvr.command()[0] == str(cuda)
    assert uvr.command()[1].endswith("uvr_cli.py")
    assert catalog.managed()


def test_pinned_transfer_reports_size_and_clears_when_done(tmp_path, monkeypatch):
    data = b"model fixture"
    monkeypatch.setattr(catalog, "FOLDER", tmp_path)
    monkeypatch.setitem(catalog.MODELS, "hq4", {
        "url": "https://example.invalid/fixture.onnx", "sha256": hashlib.sha256(data).hexdigest(),
    })
    samples = []

    class Download(io.BytesIO):
        headers = {"Content-Length": str(len(data))}

        def read(self, size):
            samples.append(catalog.transfer_status())
            return super().read(size)

    monkeypatch.setattr(catalog.urllib.request, "urlopen", lambda *_a, **_kw: Download(data))
    catalog.install_with_progress("hq4", catalog.install)
    assert samples[0]["total"] == len(data)
    assert samples[-1]["downloaded"] == len(data)
    assert samples[-1]["asset"] == "fixture.onnx"
    assert catalog.transfer_status() is None
