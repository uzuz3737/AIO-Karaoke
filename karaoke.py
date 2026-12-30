"""Source installer and single-server launcher for Linux, Windows and macOS."""

import argparse
from importlib.util import find_spec
from ipaddress import ip_address
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import venv
import zipfile

from scripts import component_setup, local_tools, python_packages, uvr_install

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
UI = ROOT / "out/index.html"
UPDATE_DONE = "KARAOKE_SETUP_PULL_DONE"


def run(*args, **kwargs):
    subprocess.run(args, cwd=ROOT, check=True, **kwargs)


def update_source() -> bool:
    """Pull the current branch's upstream and report whether the source changed."""
    git = shutil.which("git")
    if not git or not (ROOT / ".git").exists():
        print("Skipping the Git update. This folder needs Git and a repository checkout.", flush=True)
        return False

    def inspect(*args, check=True):
        return subprocess.run([git, *args], cwd=ROOT, check=check, capture_output=True, text=True)

    if inspect("rev-parse", "--verify", "--quiet", "@{upstream}", check=False).returncode:
        print("Skipping the Git update. This branch has no configured upstream.", flush=True)
        return False
    if inspect("status", "--porcelain", "--untracked-files=no").stdout.strip():
        print("Skipping the Git update because this checkout has local edits.", flush=True)
        return False

    before = inspect("rev-parse", "HEAD").stdout.strip()
    print("Checking Git for updates…", flush=True)
    run(git, "pull", "--ff-only", "--no-rebase", "--no-autostash")
    return inspect("rev-parse", "HEAD").stdout.strip() != before


def resume_install():
    print("Continuing with the updated launcher…", flush=True)
    command = [sys.executable, str(ROOT / "karaoke.py"), *sys.argv[1:]]
    env = {**os.environ, UPDATE_DONE: "1"}
    if os.name != "nt":
        os.execve(sys.executable, command, env)
    return subprocess.call(command, cwd=ROOT, env=env)


def doctor():
    paths = local_tools.check(("ffmpeg", "ffprobe", "node", "npm"))
    for name, path in paths.items():
        print(name, path or "missing or incompatible")
    if not paths["node"] or not paths["npm"]:
        print("Repair build tools with: python karaoke.py doctor --fix")
    if not paths["ffmpeg"] or not paths["ffprobe"]:
        print("FFmpeg is optional. Install it in Settings → Components when you need processing.")
    local_tools.configure_uvr(ROOT)
    uvr = uvr_install.command()
    print("UVR 6", shutil.which(uvr[0]) or "missing, open Settings → Components")
    print("UVR compute", uvr_install.device_info())
    if models := os.getenv("UVR_MODELS_DIR"):
        print("UVR models", models)
    print("MelBand models", os.environ["MELBAND_MODELS_DIR"])
    print("Python environment", PYTHON.is_file(), "Static UI", UI.is_file())
    print("Free space (GiB)", shutil.disk_usage(ROOT).free // 2**30)


def parse_host(value):
    try:
        address = ip_address(value)
    except ValueError:
        if (
            len(value) <= 253
            and any(c.isalpha() for c in value)
            and all(
                re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
                for label in value.split(".")
            )
        ):
            return value.lower()
    else:
        if "%" not in value:
            return str(address)
    raise argparse.ArgumentTypeError("Use a hostname or IP address without a scheme or port.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=("setup", "install", "update", "launch", "start", "doctor"),
        nargs="?",
        default="start",
        help="setup updates and starts the studio. update rebuilds and exits. launch runs setup if needed.",
    )
    parser.add_argument(
        "--ml", action="store_true", help="Install native MelBand with setup, update or install"
    )
    parser.add_argument(
        "--asr", action="store_true", help="Install the local faster-whisper lyric transcription engine",
    )
    parser.add_argument(
        "--host",
        type=parse_host,
        help="Bind address (default 127.0.0.1). Use 0.0.0.0 for all IPv4 interfaces on a trusted network.",
    )
    parser.add_argument(
        "--no-uvr", action="store_true", help="Skip optional UVR installation (legacy compatibility flag)"
    )
    parser.add_argument("--uvr", action="store_true", help="Also install UVR 6 and FFmpeg")
    parser.add_argument("--media", action="store_true", help="Also install FFmpeg and FFprobe")
    parser.add_argument(
        "--uvr-gpu", action="store_true",
        help="Install the project-local UVR NVIDIA CUDA runtime on x64 Linux or Windows",
    )
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--open", action="store_true", help="Open the browser when starting the studio")
    parser.add_argument("--update", action="store_true", help="Update and exit when using the launch command")
    parser.add_argument("--fix", action="store_true", help="Install missing tools with doctor")
    parser.add_argument(
        "--local-tools",
        action="store_true",
        help="Install project copies even when system tools are available",
    )
    args = parser.parse_args()
    if args.update and args.command != "launch":
        parser.error("Use --update with launch, or run the update command.")
    if args.command == "launch":
        if args.update:
            args.command = "update"
        else:
            args.command = "start" if PYTHON.is_file() and UI.is_file() else "setup"
    if args.host is not None and args.command not in ("start", "setup"):
        parser.error("Use --host with start or setup.")
    args.host = args.host or "127.0.0.1"
    if not 1 <= args.port <= 65535:
        parser.error("Choose a port from 1 to 65535")
    if args.fix and args.command != "doctor":
        parser.error("--fix is for doctor. Setup, update and install already repair missing tools.")
    updating = args.command in ("setup", "update")
    installing = updating or args.command == "install"
    if args.asr and not installing:
        parser.error("Use --asr with setup, update or install.")
    if args.no_uvr and not installing:
        parser.error("Use --no-uvr with setup, update or install.")
    if (args.uvr or args.uvr_gpu or args.media) and not installing:
        parser.error("Use --uvr, --uvr-gpu or --media with setup, update or install.")
    if args.no_uvr and (args.uvr or args.uvr_gpu):
        parser.error("--no-uvr cannot be used with --uvr or --uvr-gpu.")
    if args.uvr_gpu and not uvr_install.gpu_target_supported():
        parser.error("--uvr-gpu is for NVIDIA CUDA on x64 Linux and Windows.")
    if args.local_tools and not (installing or args.fix):
        parser.error("Use --local-tools with setup, update, install or doctor --fix.")
    os.chdir(ROOT)
    if updating and not os.environ.pop(UPDATE_DONE, None):
        try:
            changed = update_source()
        except (OSError, subprocess.CalledProcessError):
            parser.error("Git update failed. Check the Git output above, or run install to build this checkout.")
        if changed:
            return resume_install()
    local_tools.configure(ROOT)
    if installing and args.ml and not shutil.which("git"):
        parser.error("Native MelBand needs Git on PATH. Install Git or omit --ml.")
    if installing or args.fix:
        try:
            if args.fix:
                npm = local_tools.ensure_tools(ROOT, local=args.local_tools)
            else:
                npm = local_tools.ensure_node(ROOT, local=args.local_tools)
                if args.media or args.uvr or args.uvr_gpu or args.ml:
                    local_tools.ensure_media(ROOT, local=args.local_tools)
        except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as exc:
            parser.error(
                f"Local tools installation failed: {exc}. Check connectivity and disk space, "
                "or supply working executables in runtime/bin."
            )
    if args.command == "doctor":
        doctor()
        return
    if installing:
        if args.uvr or args.uvr_gpu:
            try:
                uvr_install.ensure(ROOT, gpu=args.uvr_gpu)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                parser.error(
                    f"UVR 6 setup failed: {exc}. Retry or run setup without an optional UVR flag."
                )
        if not npm:
            parser.error("Install Node.js 22+ with npm to build the user interface.")
        if find_spec("ensurepip") is not None:
            venv.create(ENV, with_pip=True)
        else:
            venv.create(ENV, with_pip=False)
            try:
                local_tools.seed_pip(ROOT, PYTHON)
            except (OSError, ValueError, subprocess.CalledProcessError) as exc:
                parser.error(f"Could not install pip into .venv: {exc}")
        requirements = "requirements-ml.txt" if args.ml else "requirements.txt"
        upgrade = ("--upgrade",) if updating else ()
        python_packages.install(ROOT, PYTHON, *upgrade, "-r", ROOT / "backend" / requirements)
        if args.asr:
            try:
                component_setup.install_asr(ROOT)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                parser.error(f"ASR setup failed: {exc}. Retry from Settings → Components.")
        run(npm, "ci", "--no-fund", "--no-audit")
        run(npm, "run", "build", env={**os.environ, "NEXT_PUBLIC_API_URL": ""})
        if args.command in ("install", "update"):
            print("Ready. Start with", sys.executable, "karaoke.py start")
            return
        doctor()
    if not PYTHON.is_file() or not UI.is_file():
        parser.error("Run python karaoke.py setup first.")
    return start(args)


def start(args):
    if not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")):
        print("Install FFmpeg for processing from first setup or Settings → Components.")
    env = {**os.environ, "KARAOKE_BIND_HOST": args.host}
    browser_host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(args.host, args.host)
    if ":" in browser_host:
        browser_host = f"[{browser_host}]"
    url = f"http://{browser_host}:{args.port}"
    if args.host not in ("localhost", "127.0.0.1", "::1"):
        print(
            "Warning: No login is required. Anyone who can connect can change the library. "
            "Use a trusted network only.",
            flush=True,
        )
    if args.host in ("0.0.0.0", "::"):
        print(
            f"On other devices, use the server's network address and port {args.port}.", flush=True
        )
    print(f"Studio on this computer: {url}", flush=True)
    command = [
        str(PYTHON),
        "-m",
        "uvicorn",
        "app.main:app",
        "--app-dir",
        "backend",
        "--host",
        args.host,
        "--port",
        str(args.port),
        "--no-proxy-headers",
    ]
    if not args.open and os.name != "nt":
        os.execve(str(PYTHON), command, env)
    process = subprocess.Popen(command, env=env)
    try:
        if args.open:
            open_when_ready(process, url)
        return process.wait()
    except KeyboardInterrupt:
        try:
            return process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.terminate()
            return process.wait()


def open_when_ready(process, url):
    import time
    import urllib.request
    import webbrowser

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(80):
        if process.poll() is not None:
            return
        try:
            with opener.open(url + "/api/health", timeout=0.5) as response:
                if response.status == 200:
                    webbrowser.open(url)
                    return
        except OSError:
            pass
        time.sleep(0.15)


if __name__ == "__main__":
    sys.exit(main())
