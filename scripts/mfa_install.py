"""Install the optional lyric alignment environment under the project directory."""

import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

from . import local_tools
from .install_progress import report

_RELEASE = "2.10.0-1"
_BUILDS = {
    "linux-x64": ("linux-64", "73ffc9f5294c552c6abf3c647a014e3076a19e6dccd01286302e923a1cba9d1d"),
    "linux-arm64": ("linux-aarch64", "5f052d6b83c48b49cadd4a1819600835e8d9d33052879a9b68c9880de90e4b07"),
    "darwin-x64": ("osx-64", "0d6a447ffb45a422089b10da0ee284a975e3c511e8445d561ce527626c542324"),
    "darwin-arm64": ("osx-arm64", "488515013ecdeb3756bb81439a58d612866abecd0b3f3bbbc69de5e31a04efff"),
    "win32-x64": ("win-64.exe", "6435d25936a58e4c23c83429f5e9d925405929725a10107aa2c6b38527eadb79"),
}


def install(root: Path):
    platform = local_tools.target()
    if platform not in _BUILDS:
        raise ValueError("Local lyric alignment has no managed installer for this platform.")
    folder = root / "engines/mfa"
    folder.mkdir(parents=True, exist_ok=True)
    marker = folder / ".ready"
    tool = folder / ("micromamba.exe" if os.name == "nt" else "micromamba")
    prefix = folder / "environment"
    if marker.is_file() and tool.is_file() and (prefix / "conda-meta/history").is_file():
        return
    marker.unlink(missing_ok=True)

    artifact, digest = _BUILDS[platform]
    ready_binary = False
    if tool.is_file():
        with tool.open("rb") as stream:
            ready_binary = hashlib.file_digest(stream, "sha256").hexdigest() == digest
    if not ready_binary:
        url = f"https://github.com/mamba-org/micromamba-releases/releases/download/{_RELEASE}/micromamba-{artifact}"
        with tempfile.TemporaryDirectory(dir=folder) as work:
            binary = local_tools.fetch({"url": url, "sha256": digest}, Path(work))
            binary.chmod(0o755)
            binary.replace(tool)

    mamba = [str(tool), "--root-prefix", str(root / "runtime/cache/mamba")]
    env = {**os.environ, "MFA_ROOT_DIR": str(root / "models/mfa"), "HF_HUB_DISABLE_TELEMETRY": "1"}
    if bundle := os.getenv("SSL_CERT_FILE") or os.getenv("REQUESTS_CA_BUNDLE"):
        env.setdefault("MAMBA_SSL_VERIFY", bundle)
    report("aligner")
    subprocess.run([
        *mamba, "create", "--yes", "--prefix", str(prefix), "--override-channels",
        "--channel", "conda-forge", "montreal-forced-aligner=3.3.*", "kaldi=*=cpu*", "pythainlp",
    ], check=True, env=env)
    marker.touch()
