import asyncio
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import AsyncMock
from zipfile import ZipFile

import httpx
import pytest

from app.services import alignment_models, asr
from app.services.errors import PipelineError
from app.workers import mfa_runner, mixed_alignment_runner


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
    mfa_runner.main("fixture.wav", str(transcript), str(output), "en", "model.zip", "words.dict", "1200", "4500")
    assert calls[0][0] == "ffmpeg"
    assert calls[0][calls[0].index("-ss") + 1] == "1.200"
    assert calls[0][calls[0].index("-t") + 1] == "3.300"
    assert calls[1][0] == sys.executable and calls[1][2:4] == ["--mfa-cli", "align_one"]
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


def test_mixed_section_planning_uses_lyric_order_and_non_overlapping_audio():
    thai = "แสงไฟยังสว่าง"
    lines = [thai, "A window opens", "The rain has stopped", thai, "An extra unrecorded line"]
    intervals = [(1000, 2200, thai), (2500, 3700, lines[1]), (3900, 5000, lines[2]), (5300, 6500, thai)]
    detected = []

    def detect(start, end):
        detected.append((start, end))
        return "en", 0.9, [("en", 0.9)]

    sections, estimates = mixed_alignment_runner.plan_sections(lines, intervals, 8000, detect)
    assert [(section.language, section.line_indexes) for section in sections] == [
        ("th", [0]), ("en", [1, 2]), ("th", [3]),
    ]
    assert detected == [(2500, 3700), (3900, 5000)]
    assert sections[0].end_ms <= sections[1].start_ms < sections[1].end_ms <= sections[2].start_ms
    assert [estimate["text"] for estimate in estimates if estimate] == lines[:4]


def test_mixed_section_planning_recognizes_the_audio_between_existing_anchors():
    lines = ["แสงไฟยังสว่าง", "A window opens", "เราเดินต่อไป"]
    detected = []

    def recover(start, end):
        detected.append((start, end))
        return [(2500, 3600, lines[1])]

    sections, _ = mixed_alignment_runner.plan_sections(
        lines, [(800, 1800, lines[0]), (4000, 4900, lines[2])], 5600,
        lambda *_: ("en", 0.9, [("en", 0.9)]), recover=recover,
    )
    assert detected == [(1800, 4000)]
    assert [(section.language, section.line_indexes) for section in sections] == [
        ("th", [0]), ("en", [1]), ("th", [2]),
    ]


@pytest.mark.parametrize(("line", "recognized", "language"), [
    ("النَّافِذَةُ مَفْتُوحَةٌ", ["النافذة", "مفتوحة"], "ar"),
    ("חֲלוֹן פָּתוּחַ", ["חלון", "פתוח"], "he"),
])
def test_mixed_estimates_preserve_supplied_vocalization(line, recognized, language):
    _, estimates = mixed_alignment_runner.plan_sections(
        [line], [(500, 1000, recognized[0]), (1100, 1500, recognized[1])], 2500,
        lambda *_: (language, 0.9, [(language, 0.9)]),
    )
    cue = estimates[0]
    assert cue["text"] == line
    assert [line[word["start_char"]:word["end_char"]] for word in cue["words"]] == line.split()


@pytest.mark.parametrize("retry_thai", [False, True])
def test_mixed_alignment_batches_models_and_preserves_unmatched_lines(tmp_path, monkeypatch, retry_thai):
    thai = "แสงไฟยังสว่าง"
    arabic = "النافذة مفتوحة"
    lines = [thai, "The window opens", arabic, "An extra unrecorded line", thai]
    locations = [("th", 800, 2400, 0), ("en", 3000, 5400, 1), ("ar", 5600, 6500, 2), ("th", 6800, 8000, 4)]
    worker_calls = []
    batch_calls = []
    stages = []

    async def run_worker(args, output, env, should_cancel, *, progress=None, task=None, cwd=None, on_device=None):
        if "-m" in args:
            assert args[2] == "app.workers.mixed_alignment_runner"
            on_device("cuda")
            progress(40)
            return {
                "sections": [dict(language=language, start_ms=start, end_ms=end, line_indexes=[index])
                             for language, start, end, index in locations],
                "estimates": [None, None, {
                    "start_ms": 5700, "end_ms": 6400, "text": arabic, "words": [
                        {"start_ms": 5700, "end_ms": 6000, "start_char": 0, "end_char": 7},
                        {"start_ms": 6000, "end_ms": 6400, "start_char": 8, "end_char": 14},
                    ],
                }, None, None],
            }
        if "--batch" in args:
            _, _, _, _, manifest, _, language, _, _ = args
            sections = json.loads(Path(manifest).read_text(encoding="utf-8"))
            batch_calls.append((language, len(sections)))
            if retry_thai and language == "th":
                raise PipelineError("A difficult section failed to align.")
            return {"tiers": {"words": {"entries": [
                [section["start_ms"] / 1000 + 0.2, section["start_ms"] / 1000 + 0.8, section["text"]]
                for section in sections
            ]}}}
        _, _, _, transcript, _, language, acoustic, _, start, end = args
        line = output.with_name("lyrics.lab").read_text(encoding="utf-8")
        assert str(output.with_name("lyrics.lab")) == transcript
        worker_calls.append((language, acoustic, start, end, line))
        return {"tiers": {"words": {"entries": [[0.2, 0.8, line]]}}}

    async def model_paths(key, root, should_cancel):
        return root / f"{key}.zip", root / f"{key}.dict"

    download = AsyncMock(side_effect=model_paths)
    monkeypatch.setattr(asr, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(asr, "asr_interpreter", lambda: "whisper-python")
    monkeypatch.setattr(asr, "mfa_command", lambda: ["mfa-python"])
    monkeypatch.setattr(asr, "ensure_model", download)
    transcriber = asr.Transcriber()
    monkeypatch.setattr(transcriber, "_run_worker", run_worker)
    track = asyncio.run(transcriber.run(
        tmp_path / "fixture.wav", None, lambda *args: stages.append(args), lambda: False,
        engine="mfa", text="\n".join(lines), alignment_model="auto",
    ))
    assert [call.args[0] for call in download.await_args_list] == ["thai_mfa", "english_us_arpa"]
    assert batch_calls == [("th", 2), ("en", 1)]
    retried = [(lang, int(start), int(end), line) for lang, _, start, end, line in worker_calls]
    assert retried == ([("th", 800, 2400, thai), ("th", 6800, 8000, thai)] if retry_thai else [])
    assert [(cue.start_ms, cue.end_ms, cue.text) for cue in track.cues] == [
        (1000, 1600, thai), (3200, 3800, lines[1]), (5700, 6400, arabic), (7000, 7600, thai),
    ]
    assert [(cue.words[0].start_ms, cue.words[0].end_ms) for cue in track.cues] == [
        (1000, 1600), (3200, 3800), (5700, 6000), (7000, 7600),
    ]
    assert track.language == "mul" and track.alignment_model == "auto"
    assert track.alignment_models_used == ["thai_mfa", "english_us_arpa"]
    assert track.estimated_cue_count == 1
    assert track.whisper_device == "cuda"
    assert track.unmatched_lines == [lines[3]]
    assert stages[:2] == [(5, "detecting_lyric_sections"), (7, "detecting_lyric_sections (GPU)")]
    assert [value for value, _ in stages] == sorted(value for value, _ in stages)


def test_fast_lyric_timing_uses_only_the_recognition_worker(tmp_path, monkeypatch):
    text = "The window opens"

    async def run_worker(args, output, env, should_cancel, **kwargs):
        assert args[2] == "app.workers.mixed_alignment_runner" and len(args) == 7
        return {
            "sections": [{"line_indexes": [0], "language": None}],
            "estimates": [{"text": text, "start_ms": 1000, "end_ms": 2300, "words": [
                {"start_char": 0, "end_char": 3, "start_ms": 1000, "end_ms": 1200},
            ]}],
        }

    monkeypatch.setattr(asr, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(asr, "mfa_command", lambda: pytest.fail("Fast timing should skip MFA."))
    monkeypatch.setattr(asr, "asr_interpreter", lambda: "whisper-python")
    transcriber = asr.Transcriber()
    monkeypatch.setattr(transcriber, "_run_worker", run_worker)
    track = asyncio.run(transcriber.run(
        tmp_path / "fixture.wav", None, lambda *args: None, lambda: False,
        engine="mfa", alignment_model="fast", text=text,
    ))
    assert track.alignment_model == "fast" and track.estimated_cue_count == 1
    assert track.cues[0].text == text and track.cues[0].words[0].end_ms == 1200
