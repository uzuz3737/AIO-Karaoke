# AIO Karaoke launcher arguments

Run the launcher from the `AIO-Karaoke` folder. For cloning and first-time installation, follow the [quick start](README.md#quick-start).

## Usage

**Linux and macOS**

```text
python3 karaoke.py [command] [--local-tools] [--fix] [--ml] [--host HOST] [--port PORT] [--open]
```

**Windows PowerShell**

```text
py -3.12 karaoke.py [command] [--local-tools] [--fix] [--ml] [--host HOST] [--port PORT] [--open]
```

Brackets mark optional arguments. Choose one command. Omitting the command runs `start`.

## Commands

| Command | What it does | Applicable flags |
| --- | --- | --- |
| `setup` | Installs missing tools and dependencies, builds the interface, runs diagnostics and starts the studio. | `--local-tools`, `--ml`, `--host HOST`, `--port PORT`, `--open` |
| `install` | Installs missing tools, creates or reuses `.venv`, installs dependencies and builds the interface. Exits after the build. | `--local-tools`, `--ml` |
| `doctor` | Reports tool locations, Python environment and interface availability, and free disk space. | `--fix`, optionally with `--local-tools` |
| `start` | Starts the installed studio using the existing environment and interface. | `--host HOST`, `--port PORT`, `--open` |

## Flags

| Flag | Default | Effect |
| --- | --- | --- |
| `-h`, `--help` | Off | Prints launcher help and exits. |
| `--local-tools` | Off | Use project copies of Node.js, npm, FFmpeg and FFprobe even when the system already provides them. Reuses healthy local copies. |
| `--fix` | Off | With `doctor`, install missing or broken tool pairs in `runtime/`. Skips the UI build and Python dependency installation. |
| `--ml` | Off | Installs native MelBand dependencies. The first separation may download model weights. Install UVR 6 separately if you prefer that engine. |
| `--host HOST` | `127.0.0.1` | Bind to a local IP or hostname. Use `0.0.0.0` for all IPv4 interfaces or `::` for IPv6. Supply the port separately. |
| `--port PORT` | `8000` | Selects a local port. Use an available integer from 1 through 65535. |
| `--open` | Off | Asks the local browser to open the studio once the health check succeeds. Omit on headless systems. |

The server is local to this computer by default. For [trusted network access](README.md#trusted-network-access), use the server’s actual IP in the browser. With a wildcard address, `--open` uses loopback on the server. The studio has no login. Stop the server with Ctrl+C before starting another instance for the same library.

## Examples

Each row is a separate task. Use the column for your system.

| Task | Linux and macOS | Windows PowerShell |
| --- | --- | --- |
| Repair missing tools | `python3 karaoke.py doctor --fix` | `py -3.12 karaoke.py doctor --fix` |
| Install all four tools locally | `python3 karaoke.py doctor --fix --local-tools` | `py -3.12 karaoke.py doctor --fix --local-tools` |
| Install and launch with local tools | `python3 karaoke.py setup --local-tools --open` | `py -3.12 karaoke.py setup --local-tools --open` |
| Install and launch with MelBand | `python3 karaoke.py setup --ml --open` | `py -3.12 karaoke.py setup --ml --open` |
| Add MelBand to an existing installation | `python3 karaoke.py install --ml` | `py -3.12 karaoke.py install --ml` |
| Start without opening a browser | `python3 karaoke.py start` | `py -3.12 karaoke.py start` |
| Open the studio on port 8100 | `python3 karaoke.py start --port 8100 --open` | `py -3.12 karaoke.py start --port 8100 --open` |
| Listen on all IPv4 interfaces | `python3 karaoke.py start --host 0.0.0.0 --port 8000` | `py -3.12 karaoke.py start --host 0.0.0.0 --port 8000` |
| Show built-in help | `python3 karaoke.py --help` | `py -3.12 karaoke.py --help` |

For storage paths, model locations and processing settings, see [the environment variable examples](.env.example). Set backend variables in your shell before launching the studio.
