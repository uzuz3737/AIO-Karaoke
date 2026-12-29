"""Source installer and single-server launcher for Linux, Windows and macOS."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
UI = ROOT / "out/index.html"


def run(*args, **kwargs):
    subprocess.run(args, cwd=ROOT, check=True, **kwargs)


def doctor():
    for name in ("ffmpeg", "ffprobe", "node", "npm", "UVR_CLI"):
        print(name, shutil.which(name) or "not found")
    print("Python environment", PYTHON.is_file(), "Static UI", UI.is_file())
    print("Free space (GiB)", shutil.disk_usage(ROOT).free // 2**30)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=("setup", "install", "start", "doctor"),
        nargs="?",
        default="start",
        help="setup installs, checks and starts the studio. Use start for later launches.",
    )
    parser.add_argument(
        "--ml", action="store_true", help="Install native MelBand with setup or install"
    )
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--open", action="store_true", help="Open the studio in the local browser")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Choose a port from 1 to 65535")
    os.chdir(ROOT)
    os.environ["PATH"] = str(ROOT / "runtime/bin") + os.pathsep + os.environ.get("PATH", "")
    if args.command == "doctor":
        doctor()
        return
    if args.command in ("setup", "install"):
        npm = shutil.which("npm")
        if not npm:
            parser.error("Install Node.js 22+ with npm to build the user interface.")
        venv.create(ENV, with_pip=True)
        requirements = "requirements-ml.txt" if args.ml else "requirements.txt"
        run(PYTHON, "-m", "pip", "install", "-r", ROOT / "backend" / requirements)
        run(npm, "ci", "--no-fund", "--no-audit")
        run(npm, "run", "build", env={**os.environ, "NEXT_PUBLIC_API_URL": ""})
        if args.command == "install":
            print("Ready. Start with", sys.executable, "karaoke.py start")
            return
        doctor()
    if not PYTHON.is_file() or not UI.is_file():
        parser.error("Run python karaoke.py setup first.")
    return start(args)


def start(args):
    if not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")):
        print("Processing requires ffmpeg and ffprobe on PATH or in runtime/bin.")
    url = f"http://127.0.0.1:{args.port}"
    print(f"Studio on this computer: {url}", flush=True)
    command = [
        str(PYTHON),
        "-m",
        "uvicorn",
        "app.main:app",
        "--app-dir",
        "backend",
        "--host",
        "127.0.0.1",
        "--port",
        str(args.port),
        "--no-proxy-headers",
    ]
    if not args.open and os.name != "nt":
        os.execv(str(PYTHON), command)
    process = subprocess.Popen(command)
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
