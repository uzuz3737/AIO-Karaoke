import asyncio
from io import BytesIO
import subprocess
import sys
from zipfile import ZipFile

import httpx
import pytest

from app.services import alignment_models, asr
from app.services.errors import PipelineError
from app.workers import mfa_runner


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
    assert mfa_runner.tokenize("你好世界！", "zh", dictionary) == "你好 世界"
    assert mfa_runner.tokenize("Hello world!", "en", dictionary) == "Hello world!"


def test_mfa_retries_a_beam_failure_with_a_wider_beam(tmp_path, monkeypatch):
    transcript = tmp_path / "lyrics.lab"
    transcript.write_text("A sample line", encoding="utf-8")
    output = tmp_path / "subtitles.json"
    calls = []

    def run(args):
        calls.append(args)
        if len(calls) == 2:
            return subprocess.CompletedProcess(
                args, 1, "AlignerError: Could not align the file with the current beam size (10).",
            )
        if len(calls) == 3:
            output.write_text("{}", encoding="utf-8")
        return subprocess.CompletedProcess(args, 0, "")

    monkeypatch.setattr(mfa_runner, "run_tool", run)
    mfa_runner.main("fixture.wav", str(transcript), str(output), "en", "model.zip", "words.dict")
    assert calls[0][0] == "ffmpeg"
    assert calls[1][:2] == ["mfa", "align_one"]
    assert calls[2] == [*calls[1], "--beam", "100", "--retry_beam", "400"]


def test_mfa_reports_tool_errors_without_retrying_unrelated_failures(tmp_path, monkeypatch):
    transcript = tmp_path / "lyrics.lab"
    transcript.write_text("A sample line", encoding="utf-8")
    diagnostic = "OSError: [WinError 126] The specified module could not be found."
    calls = []

    def run(args):
        calls.append(args)
        if args[0] == "ffmpeg":
            return subprocess.CompletedProcess(args, 0, "")
        return subprocess.CompletedProcess(args, 1, diagnostic)

    monkeypatch.setattr(mfa_runner, "run_tool", run)
    with pytest.raises(SystemExit) as error:
        mfa_runner.main("fixture.wav", str(transcript), str(tmp_path / "subtitles.json"),
                        "en", "model.zip", "words.dict")
    assert diagnostic in str(error.value)
    assert len(calls) == 2


def test_alignment_service_keeps_the_worker_diagnostic(tmp_path, monkeypatch):
    worker = tmp_path / "backend/app/workers/mfa_runner.py"
    worker.parent.mkdir(parents=True)
    worker.write_text(
        "import sys\nprint('Montreal Forced Aligner exited with code 1.', file=sys.stderr)\n"
        "print('Le modèle est illisible.', file=sys.stderr)\nsys.exit(1)\n",
        encoding="utf-8",
    )

    async def model_paths(key, root, should_cancel):
        return root / "model.zip", root / "words.dict"

    monkeypatch.setattr(asr, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(asr, "mfa_command", lambda: [sys.executable])
    monkeypatch.setattr(asr, "ensure_model", model_paths)
    with pytest.raises(PipelineError) as error:
        asyncio.run(asr.Transcriber().run(
            tmp_path / "fixture.wav", "en", lambda *_: None, lambda: False,
            engine="mfa", text="A sample line", alignment_model="english_us_arpa",
        ))
    assert str(error.value).startswith("Lyric alignment failed (English (US)).")
    assert "Le modèle est illisible." in str(error.value)
