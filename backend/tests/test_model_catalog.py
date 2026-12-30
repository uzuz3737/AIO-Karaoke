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
