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
    monkeypatch.setattr(karaoke.local_tools, "configure", Mock())
    monkeypatch.setattr(karaoke.local_tools, "ensure_tools", Mock(return_value="npm"))
    monkeypatch.setattr(karaoke.local_tools, "ensure_node", Mock(return_value="npm"))
    monkeypatch.setattr(karaoke.local_tools, "ensure_media", Mock())
    monkeypatch.setattr(karaoke.local_tools, "seed_pip", Mock())
    monkeypatch.setattr(karaoke.python_packages, "install", Mock())
    monkeypatch.setattr(karaoke.uvr_install, "ensure", Mock())
    monkeypatch.setattr(karaoke.venv, "create", Mock())
    monkeypatch.setattr(karaoke, "run", Mock())
    monkeypatch.setattr(karaoke, "start", Mock(return_value=0))
    monkeypatch.setattr(karaoke, "doctor", Mock())
    return karaoke


def test_setup_builds_and_launches(launcher, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["karaoke.py", "setup", "--ml", "--open", "--port", "8100"])
    assert launcher.main() == 0
    ci, build = launcher.run.call_args_list
    assert launcher.python_packages.install.call_args.args[-1].name == "requirements-ml.txt"
    assert ci.args[:2] == ("npm", "ci")
    assert build.args == ("npm", "run", "build")
    launcher.uvr_install.ensure.assert_not_called()
    launcher.doctor.assert_called_once()
    args = launcher.start.call_args.args[0]
    assert args.host == "127.0.0.1" and args.port == 8100 and args.open


def test_install_does_not_launch(launcher, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["karaoke.py", "install"])
    launcher.main()
    assert launcher.python_packages.install.call_args.args[-1].name == "requirements.txt"
    launcher.local_tools.ensure_node.assert_called_once_with(launcher.ROOT, local=False)
    launcher.local_tools.ensure_media.assert_not_called()
    launcher.uvr_install.ensure.assert_not_called()
    launcher.start.assert_not_called()


def test_failed_build_never_starts_old_ui(launcher, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["karaoke.py", "setup"])
    launcher.run.side_effect = [None, CalledProcessError(1, "npm run build")]
    with pytest.raises(CalledProcessError):
        launcher.main()
    launcher.start.assert_not_called()


def test_repair_tools_only(launcher, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["karaoke.py", "doctor", "--fix", "--local-tools"])
    launcher.main()
    launcher.local_tools.ensure_tools.assert_called_once_with(launcher.ROOT, local=True)
    launcher.doctor.assert_called_once()
    launcher.run.assert_not_called()
    launcher.start.assert_not_called()


@pytest.mark.parametrize("command", ["doctor", "start"])
def test_normal_commands_never_download_tools(launcher, monkeypatch, command):
    monkeypatch.setattr(sys, "argv", ["karaoke.py", command])
    launcher.main()
    launcher.local_tools.ensure_tools.assert_not_called()
    launcher.uvr_install.ensure.assert_not_called()
    launcher.run.assert_not_called()


def test_bad_download_stops_before_build(launcher, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["karaoke.py", "setup"])
    launcher.local_tools.ensure_node.side_effect = ValueError("damaged archive")
    with pytest.raises(SystemExit):
        launcher.main()
    launcher.run.assert_not_called()
    launcher.start.assert_not_called()


def test_without_ensurepip_seeds_only_the_project_env(launcher, monkeypatch):
    monkeypatch.setattr(launcher, "find_spec", lambda _: None)
    monkeypatch.setattr(sys, "argv", ["karaoke.py", "install"])
    launcher.main()
    launcher.venv.create.assert_called_once_with(launcher.ENV, with_pip=False)
    launcher.local_tools.seed_pip.assert_called_once_with(launcher.ROOT, launcher.PYTHON)


@pytest.mark.parametrize(
    "host, browser",
    [
        ("0.0.0.0", "127.0.0.1"),
        ("::", "[::1]"),
        ("::1", "[::1]"),
        ("192.168.1.10", "192.168.1.10"),
        ("studio.local", "studio.local"),
    ],
)
def test_bind_and_browser_targets(monkeypatch, host, browser):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    import karaoke

    process = Mock()
    process.wait.return_value = 0
    spawn = Mock(return_value=process)
    ready = Mock()
    monkeypatch.setattr(karaoke.subprocess, "Popen", spawn)
    monkeypatch.setattr(karaoke, "open_when_ready", ready)
    args = karaoke.argparse.Namespace(host=host, port=8012, open=True)
    assert karaoke.start(args) == 0
    command = spawn.call_args.args[0]
    assert command[command.index("--host") + 1] == host
    assert spawn.call_args.kwargs["env"]["KARAOKE_BIND_HOST"] == host
    ready.assert_called_once_with(process, f"http://{browser}:8012")


@pytest.mark.parametrize("command", ["start", "setup"])
def test_custom_host(launcher, monkeypatch, command):
    monkeypatch.setattr(sys, "argv", ["karaoke.py", command, "--host", "0.0.0.0"])
    launcher.main()
    assert launcher.start.call_args.args[0].host == "0.0.0.0"


@pytest.mark.parametrize("host", ["", "http://studio", "host:8111", "*", "999.0.0.1", "a/b"])
def test_bad_host_stops_before_install(launcher, monkeypatch, host):
    monkeypatch.setattr(sys, "argv", ["karaoke.py", "setup", "--host", host])
    with pytest.raises(SystemExit):
        launcher.main()
    launcher.local_tools.ensure_tools.assert_not_called()
    launcher.start.assert_not_called()


def test_install_without_uvr(launcher, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["karaoke.py", "install", "--no-uvr"])
    launcher.main()
    launcher.uvr_install.ensure.assert_not_called()
    launcher.run.assert_called()


def test_install_uvr_gpu(launcher, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["karaoke.py", "install", "--uvr-gpu"])
    monkeypatch.setattr(launcher.uvr_install, "gpu_target_supported", lambda: True)
    launcher.main()
    launcher.uvr_install.ensure.assert_called_once_with(launcher.ROOT, gpu=True)
    launcher.start.assert_not_called()
