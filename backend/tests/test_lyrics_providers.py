import asyncio

import httpx
import pytest

from app.services import lyrics_providers
from app.services.errors import PipelineError


def mock_http(monkeypatch, handler):
    client = httpx.AsyncClient
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(lyrics_providers.httpx, "AsyncClient",
                        lambda **kwargs: client(transport=transport, **kwargs))


def test_audioshake_alignment_resumes_the_existing_task(tmp_path, monkeypatch):
    monkeypatch.setenv("KARAOKE_AUDIOSHAKE_API_KEY", "fixture-key")
    audio = tmp_path / "vocals.wav"
    audio.write_bytes(b"fixture audio")
    posts = []

    def request(req):
        if req.url.host == "cdn.audioshake.ai":
            assert "x-api-key" not in req.headers
            return httpx.Response(200, text="1\n00:00:00,100 --> 00:00:02,500\nFixture line\n")
        assert req.headers["x-api-key"] == "fixture-key"
        if req.method == "POST":
            posts.append(req.url.path)
            if req.url.path == "/assets":
                return httpx.Response(200, json={"id": f"uploaded-{len(posts)}"})
            assert req.url.path == "/tasks"
            assert b'"transcriptAssetId":"uploaded-2"' in req.content
            return httpx.Response(200, json={"id": "task-fixture"})
        assert req.url.path == "/tasks/task-fixture"
        return httpx.Response(200, json={"targets": [{
            "status": "completed", "output": [{"format": "srt", "link": "https://cdn.audioshake.ai/output.srt"}],
        }]})

    mock_http(monkeypatch, request)
    tasks = []
    first = asyncio.run(lyrics_providers.cloud_captions(
        audio, "Fixture line", "en", tasks.append, None, lambda *_: None, lambda: None,
    ))
    resumed = asyncio.run(lyrics_providers.cloud_captions(
        audio, "Fixture line", "en", tasks.append, tasks[0], lambda *_: None, lambda: None,
    ))
    assert first == resumed
    assert first.cues[0].start_ms == 100
    assert posts == ["/assets", "/assets", "/tasks"]
    assert tasks == ["task-fixture"]


def test_musixmatch_uses_licensed_text_and_rejects_preview(monkeypatch):
    monkeypatch.setenv("KARAOKE_MUSIXMATCH_API_KEY", "fixture-key")
    detail = {"lyrics_body": "Test lines", "lyrics_copyright": "Example rights holder"}

    def request(req):
        assert req.url.params["apikey"] == "fixture-key"
        if req.url.path.endswith("/matcher.track.get"):
            assert req.url.params["q_artist"] == "Fixture artist"
            body = {"track": {"track_id": 12, "track_name": "Test", "artist_name": "Fixture artist"}}
        else:
            assert req.url.params["track_id"] == "12"
            body = {"lyrics": detail}
        return httpx.Response(200, json={"message": {"header": {"status_code": 200}, "body": body}})

    mock_http(monkeypatch, request)
    match = asyncio.run(lyrics_providers.licensed_lyrics("Test", "Fixture artist"))
    assert match["text"] == "Test lines" and match["attribution"] == "Example rights holder"
    detail["lyrics_body"] = "Preview lyrics\n******* This Lyrics is NOT for Commercial use *******"
    with pytest.raises(PipelineError, match="only includes a preview"):
        asyncio.run(lyrics_providers.licensed_lyrics("Test", "Fixture artist"))
