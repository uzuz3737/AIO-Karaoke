"""Check launcher sequencing without downloading dependencies or opening a browser."""
import sys
from pathlib import Path
from subprocess import CalledProcessError
from unittest.mock import Mock

import pytest


@pytest.fixture
def launcher(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    import karaoke

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(karaoke, "ROOT", tmp_path)
    monkeypatch.setattr(karaoke, "PYTHON", Path(sys.executable))
    monkeypatch.setattr(karaoke, "UI", tmp_path / "index.html")
    karaoke.UI.touch()
    monkeypatch.setattr(karaoke.shutil, "which", lambda name: name)
    monkeypatch.setattr(karaoke.venv, "create", Mock())
    monkeypatch.setattr(karaoke, "run", Mock())
    monkeypatch.setattr(karaoke, "start", Mock(return_value=0))
    monkeypatch.setattr(karaoke, "doctor", Mock())
    return karaoke


def test_setup_builds_and_launches(launcher, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["karaoke.py", "setup", "--ml", "--open", "--port", "8100"])
    assert launcher.main() == 0
    pip, ci, build = launcher.run.call_args_list
    assert pip.args[-1].name == "requirements-ml.txt"
    assert ci.args[:2] == ("npm", "ci")
    assert build.args == ("npm", "run", "build")
    launcher.doctor.assert_called_once()
    args = launcher.start.call_args.args[0]
    assert args.port == 8100 and args.open


def test_install_does_not_launch(launcher, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["karaoke.py", "install"])
    launcher.main()
    assert launcher.run.call_args_list[0].args[-1].name == "requirements.txt"
    launcher.start.assert_not_called()


def test_failed_build_never_starts_old_ui(launcher, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["karaoke.py", "setup"])
    launcher.run.side_effect = [None, None, CalledProcessError(1, "npm run build")]
    with pytest.raises(CalledProcessError):
        launcher.main()
    launcher.start.assert_not_called()
