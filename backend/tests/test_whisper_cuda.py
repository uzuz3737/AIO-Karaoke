import asyncio
from pathlib import Path
import sys

import pytest

from app.services import asr, whisper_cuda


@pytest.mark.parametrize(("backend_device", "failure"), [
    ("cuda", ""), ("cuda", "runtime"), ("cuda", "loader"), ("mps", "runtime"),
])
def test_whisper_worker_and_cpu_fallback(tmp_path, monkeypatch, backend_device, failure):
    backend = tmp_path / "backend"
    app = backend / "app"
    workers = app / "workers"
    workers.mkdir(parents=True)
    for folder in (app, workers):
        (folder / "__init__.py").touch()
    script = workers / "asr_runner.py"
    script.write_text(
        f"failure = {failure!r}\n"
        f"backend_device = {backend_device!r}\n"
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "attempts, output = map(Path, sys.argv[1:3])\n"
        "device = os.getenv('KARAOKE_WHISPER_DEVICE', 'auto')\n"
        "with attempts.open('a') as log: log.write(device + '\\n')\n"
        "if device != 'cpu' and failure == 'loader':\n"
        "    sys.exit('Library libcublas.so.12 is missing')\n"
        "print('whisper-device:' + ('cpu' if device == 'cpu' else backend_device), flush=True)\n"
        "if device != 'cpu' and failure:\n"
        "    print(45, flush=True)\n"
        "    output.write_text('partial')\n"
        "    sys.exit(backend_device + ' out of memory')\n"
        "assert not output.exists()\n"
        "output.write_text(json.dumps({'cues': [{'start_ms': 0, 'end_ms': 100, 'text': 'fixture'}]}))\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(asr, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(asr, "asr_interpreter", lambda: sys.executable)
    monkeypatch.setattr(asr, "whisper_environment", lambda root, python, env: env)
    monkeypatch.setenv("KARAOKE_WHISPER_DEVICE", "auto")
    stages = []
    log = tmp_path / "attempts.txt"
    track = asyncio.run(asr.Transcriber().run(
        log, None, lambda *stage: stages.append(stage), lambda: False,
    ))
    assert track.whisper_device == ("cpu" if failure else backend_device)
    assert track.cues[0].text == "fixture"
    assert log.read_text().splitlines() == (["auto", "cpu"] if failure else ["auto"])
    assert any(stage == "retrying_whisper_on_cpu" for _, stage in stages) == bool(failure)
    if failure == "runtime":
        assert stages[-1] == (45, "transcribing_lyrics (CPU)")


@pytest.mark.parametrize(("code", "device", "expected"), [(-11, None, True), (-11, "cpu", False)])
def test_abnormal_worker_exit_can_retry_only_before_or_during_cuda(code, device, expected):
    assert asr.retry_whisper_on_cpu(device, code, "") is expected


def test_cuda_path_order_supports_optional_runtime_and_existing_uvr(tmp_path):
    standalone = tmp_path / "engines/asr-cuda"
    runtime = standalone / "nvidia/cublas/lib"
    runtime.mkdir(parents=True)
    (standalone / ".ready").touch()
    uvr = tmp_path / "engines/uvr6/.venv-cuda"
    uvr_libs = uvr / "lib/python3.12/site-packages/nvidia/cudnn/lib"
    uvr_libs.mkdir(parents=True)
    (uvr / ".ready").touch()
    python = tmp_path / "engines/asr/.venv/bin/python"
    orphan = python.parent.parent / "lib/python3.12/site-packages/nvidia/cuda_runtime/lib"
    orphan.mkdir(parents=True)
    assert whisper_cuda.cuda_library_dirs(tmp_path, str(python), windows=False) == [
        str(runtime), str(uvr_libs), str(orphan),
    ]
    win_runtime = standalone / "nvidia/cublas/bin"
    win_runtime.mkdir()
    win_uvr = uvr / "Lib/site-packages/torch/lib"
    win_uvr.mkdir(parents=True)
    assert whisper_cuda.cuda_library_dirs(tmp_path, str(Path("Scripts/python.exe")), windows=True) == [
        str(win_runtime), str(runtime), str(win_uvr),
    ]
