"""Exercise the offline parts of the portable tool installer."""

import io
import os
from pathlib import Path
from unittest.mock import Mock

import pytest


@pytest.fixture
def tools(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts import local_tools

    monkeypatch.setattr(local_tools.os, "environ", {"PATH": os.environ["PATH"]})
    return local_tools


def test_configure_keeps_data_under_root(tools, tmp_path):
    tools.configure(tmp_path)
    for name in [
        "PIP_CACHE_DIR",
        "npm_config_cache",
        "TORCH_HOME",
        "HF_HOME",
        "MELBAND_MODELS_DIR",
    ]:
        assert Path(os.environ[name]).is_relative_to(tmp_path)
    assert os.environ["PATH"].split(os.pathsep)[:2] == list(map(str, tools.tool_dirs(tmp_path)))


def test_configure_preserves_external_models(tools, tmp_path):
    os.environ["MELBAND_MODELS_DIR"] = "/existing/models"
    tools.configure(tmp_path)
    assert os.environ["MELBAND_MODELS_DIR"] == "/existing/models"
    assert "UVR_MODELS_DIR" not in os.environ


def test_reuse_healthy_tools_and_replace_old_node(tools, monkeypatch, tmp_path):
    versions = {
        "ffmpeg": "ffmpeg version 8",
        "ffprobe": "ffprobe version 8",
        tools.NPM: "10",
        "node": "v22.12.0",
    }
    monkeypatch.setattr(tools.shutil, "which", lambda name: name)
    monkeypatch.setattr(tools, "probe", lambda path, flag: versions[path])
    install = Mock()
    monkeypatch.setattr(tools, "install_group", install)
    tools.ensure_tools(tmp_path)
    install.assert_not_called()
    versions["node"] = "v18.0.0"
    tools.ensure_tools(tmp_path)
    assert install.call_args.args[1] == ("node", "npm")


def test_missing_ffprobe_installs_only_media(tools, monkeypatch, tmp_path):
    monkeypatch.setattr(tools.shutil, "which", lambda name: None if name == "ffprobe" else name)
    monkeypatch.setattr(tools, "probe", lambda path, flag: "v22.0.0" if path else "")
    install = Mock()
    monkeypatch.setattr(tools, "install_group", install)
    tools.ensure_tools(tmp_path)
    install.assert_called_once_with(tmp_path, ("ffmpeg", "ffprobe"), tools.tool_dirs(tmp_path)[1])


def test_only_bundled_uvr_uses_project_models_by_default(tools, tmp_path):
    engine = tmp_path / "engines/uvr6"
    engine.mkdir(parents=True)
    tools.configure(tmp_path)
    assert "UVR_MODELS_DIR" not in os.environ
    (engine / ("UVR_CLI.exe" if tools.WINDOWS else "UVR_CLI")).touch()
    tools.configure(tmp_path)
    assert Path(os.environ["UVR_MODELS_DIR"]) == tmp_path / "models/uvr6"


def test_corrupt_archive_preserves_existing_tools(tools, monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "target", lambda: "linux-x64")
    monkeypatch.setattr(tools.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(b"damaged"))
    dest = tmp_path / "runtime/linux-x64/media"
    dest.mkdir(parents=True)
    old = dest / "ffmpeg"
    old.write_bytes(b"unchanged")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        tools.install_group(tmp_path, ("ffmpeg", "ffprobe"), dest)
    assert old.read_bytes() == b"unchanged"
    assert list(dest.parent.iterdir()) == [dest]


@pytest.mark.parametrize("system", ["linux", "darwin", "win32"])
@pytest.mark.parametrize("machine", ["AMD64", "arm64"])
def test_platform_downloads_are_pinned(tools, monkeypatch, system, machine):
    monkeypatch.setattr(tools.sys, "platform", system)
    monkeypatch.setattr(tools.platform, "machine", lambda: machine)
    spec = tools.LOCK[tools.target()]
    for key in ("node", "ffmpeg", "ffprobe"):
        assert spec[key]["url"].startswith("https://")
        assert len(bytes.fromhex(spec[key]["sha256"])) == 32
