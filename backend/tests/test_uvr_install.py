import hashlib
import os
from pathlib import Path
from unittest.mock import Mock

import pytest


@pytest.fixture
def installer(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts import uvr_install

    monkeypatch.setattr(os, "environ", {"PATH": ""})
    monkeypatch.setattr(
        uvr_install.subprocess,
        "run",
        Mock(return_value=Mock(returncode=0, stdout=uvr_install.MODEL.encode() + b"  [known]")),
    )
    return uvr_install


def test_install_and_reuse_managed_uvr(installer, tmp_path, monkeypatch):
    python = installer.local_tools.managed_python(tmp_path)

    def install(root, interpreter):
        assert interpreter == python
        python.parent.mkdir(parents=True)
        python.touch()

    package = Mock(side_effect=install)
    model = Mock()
    monkeypatch.setattr(installer, "install_package", package)
    monkeypatch.setattr(installer, "ensure_model", model)
    installer.ensure(tmp_path)
    installer.ensure(tmp_path)
    package.assert_called_once_with(tmp_path, python)
    assert model.call_args.args[0] == tmp_path / "models/uvr6/MDX_Net_Models"
    assert installer.command() == [str(python), "-m", "uvr6.cli"]
    assert Path(os.environ["UVR_USER_DATA_DIR"]) == tmp_path / "runtime/uvr6"


@pytest.mark.parametrize("name", ["UVR_CLI", "UVR_PYTHON"])
def test_external_engine_is_preserved(installer, tmp_path, name):
    os.environ[name] = "external"
    installer.ensure(tmp_path)
    assert installer.command()[0] == "external"
    assert "UVR_MODELS_DIR" not in os.environ
    assert not list(tmp_path.iterdir())


def test_model_integrity(installer, tmp_path, monkeypatch):
    monkeypatch.setattr(
        installer,
        "SPEC",
        {
            "model": {
                "url": "https://example.org/fixture.onnx",
                "sha256": hashlib.sha256(b"valid").hexdigest(),
            }
        },
    )

    def download(spec, folder):
        path = folder / "fixture.onnx"
        path.write_bytes(b"valid")
        return path

    fetch = Mock(side_effect=download)
    monkeypatch.setattr(installer.local_tools, "fetch", fetch)
    installer.ensure_model(tmp_path)
    installer.ensure_model(tmp_path)
    fetch.assert_called_once()
    dest = tmp_path / "fixture.onnx"
    dest.write_bytes(b"other")
    with pytest.raises(ValueError, match="checksum"):
        installer.ensure_model(tmp_path)
    assert dest.read_bytes() == b"other"


def test_managed_reporter_writes_progress(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts.uvr_cli import attach_progress

    class Reporter:
        def on_progress(self, value):
            self.last_progress = value

    cli = SimpleNamespace(ConsoleReporter=Reporter)
    path = tmp_path / "progress.json"
    attach_progress(cli, path)
    reporter = cli.ConsoleReporter()
    reporter.on_progress(57.4)
    assert reporter.last_progress == 57.4
    assert json.loads(path.read_text()) == {"phase": "inferring", "percent": 57}


def test_gpu_upgrade_preserves_cpu_and_switches_only_after_ready(installer, tmp_path, monkeypatch):
    monkeypatch.setattr(installer, "gpu_target_supported", lambda: True)
    cpu, cuda = installer.local_tools.managed_interpreters(tmp_path)
    cpu.parent.mkdir(parents=True)
    cpu.touch()
    assert installer.local_tools.managed_python(tmp_path) == cpu

    def install(root, interpreter, *, cuda):
        assert cuda
        assert installer.local_tools.managed_python(root) == cpu
        interpreter.parent.mkdir(parents=True)
        interpreter.touch()

    package = Mock(side_effect=install)
    monkeypatch.setattr(installer, "install_package", package)
    monkeypatch.setattr(installer, "ensure_model", Mock())
    installer.ensure(tmp_path, gpu=True)
    assert installer.command()[0] == str(cuda)
    assert cpu.is_file()
    assert installer.local_tools.managed_python(tmp_path) == cuda

    monkeypatch.delenv("UVR_PYTHON")
    installer.ensure(tmp_path)
    package.assert_called_once_with(tmp_path, cuda, cuda=True)


def test_failed_gpu_upgrade_keeps_existing_cpu_runtime(installer, tmp_path, monkeypatch):
    monkeypatch.setattr(installer, "gpu_target_supported", lambda: True)
    cpu, cuda = installer.local_tools.managed_interpreters(tmp_path)
    for python in (cpu, cuda):
        python.parent.mkdir(parents=True)
        python.touch()
    monkeypatch.setattr(installer, "install_package", Mock(side_effect=OSError("Install failed")))
    with pytest.raises(OSError, match="Install failed"):
        installer.ensure(tmp_path, gpu=True)
    assert installer.local_tools.managed_python(tmp_path) == cpu
    assert installer.command()[0] == str(cpu)


def test_gpu_package_plan_uses_cuda_wheels_and_gpu_onnx(installer, tmp_path, monkeypatch):
    cuda_python = installer.local_tools.managed_python(tmp_path, cuda=True)
    cuda_python.parent.mkdir(parents=True)
    monkeypatch.setattr(installer.venv, "create", Mock())
    install = Mock()
    monkeypatch.setattr(installer.python_packages, "install", install)

    def fetch(_, folder):
        archive = folder / "fixture.zip"
        archive.touch()
        return archive

    monkeypatch.setattr(installer.local_tools, "fetch", fetch)
    installer.install_package(tmp_path, cuda_python, cuda=True)
    pytorch, uvr = install.call_args_list
    assert pytorch.args[:2] == uvr.args[:2] == (tmp_path, cuda_python)
    assert "https://download.pytorch.org/whl/cu128" in pytorch.args
    assert "torch==2.11.0+cu128" in pytorch.args
    assert "onnxruntime-gpu>=1.21,<1.27" in uvr.args
    assert "onnxruntime>=1.17" not in uvr.args
