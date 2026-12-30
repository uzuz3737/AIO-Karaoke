import asyncio
from io import BytesIO
from zipfile import ZipFile

import httpx

from app.services import alignment_models
from app.workers.mfa_runner import tokenize


def test_alignment_model_downloads_only_the_selected_pair(tmp_path, monkeypatch):
    payload = BytesIO()
    with ZipFile(payload, "w") as archive:
        archive.writestr("fixture", "model")
    calls = []

    def handle(request):
        path = request.url.path
        calls.append(path)
        return httpx.Response(200, content=payload.getvalue() if path.endswith(".zip") else b"hello\th e l o\n")

    client = httpx.AsyncClient
    transport = httpx.MockTransport(handle)
    monkeypatch.setattr(alignment_models.httpx, "AsyncClient", lambda **kwargs: client(transport=transport, **kwargs))
    for _ in range(2):
        acoustic, dictionary = asyncio.run(alignment_models.ensure_model(
            "english_uk_mfa", tmp_path, lambda: False,
        ))
        assert acoustic.is_file() and dictionary.is_file()
    assert calls == [
        "/MontrealCorpusTools/mfa-models/releases/download/acoustic-english_mfa-v3.1.0/english_mfa.zip",
        "/MontrealCorpusTools/mfa-models/releases/download/dictionary-english_uk_mfa-v3.1.0/english_uk_mfa.dict",
    ]


def test_unspaced_lyrics_use_the_presets_own_vocabulary(tmp_path):
    dictionary = tmp_path / "sample.dict"
    dictionary.write_text("你好世\tn\n你好\tn\n世界\tn\n", encoding="utf-8")
    assert tokenize("你好世界！", "zh", dictionary) == "你好 世界"
    assert tokenize("Hello world!", "en", dictionary) == "Hello world!"
