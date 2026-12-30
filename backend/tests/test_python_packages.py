from pathlib import Path
from subprocess import CalledProcessError
from unittest.mock import Mock


def test_uv_targets_project_environment_and_retries_with_pip(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts import python_packages

    monkeypatch.delenv("KARAOKE_PACKAGE_MANAGER", raising=False)
    monkeypatch.setattr(python_packages, "_uv_command", lambda root: ("uv",))
    run = Mock(side_effect=[CalledProcessError(1, "uv"), None])
    seed = Mock()
    monkeypatch.setattr(python_packages.subprocess, "run", run)
    monkeypatch.setattr(python_packages.local_tools, "seed_pip", seed)

    python = tmp_path / ".venv/bin/python"
    python_packages.install(tmp_path, python, "-r", "requirements.txt")

    uv, pip = run.call_args_list
    assert uv.args[0] == [
        "uv", "pip", "install", "--python", python, "--link-mode", "copy", "-r", "requirements.txt",
    ]
    assert uv.kwargs["env"]["UV_CACHE_DIR"] == str(tmp_path / "runtime/cache/uv")
    seed.assert_called_once_with(tmp_path, python)
    assert pip.args[0] == [python, "-m", "pip", "install", "--timeout", "120", "-r", "requirements.txt"]
