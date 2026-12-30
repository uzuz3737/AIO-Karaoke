# AIO Karaoke

A local karaoke studio for Linux, Windows and macOS. FastAPI serves the exported Next.js interface, media, WebSockets and SQLite API on one port, bound to localhost by default. Run one server process per library.

## Quick start

Start with Git access to the private repository and Python 3.12 or an updated Python 3.11 with the standard `venv` module. The launcher can bootstrap pip inside `.venv` when Python lacks `ensurepip`.

The installer downloads missing Node.js, npm, FFmpeg and FFprobe into the project. It checks each archive against [tools.lock.json](scripts/tools.lock.json) before unpacking it. No administrator access or permanent PATH change is needed.

Start in the folder where you want to keep the project. Run one line at a time and wait for each command to succeed. Sign in to GitHub if Git prompts you. Installation needs internet access to download dependencies and build the interface.

### 1. Clone the repository

Use the same commands on Linux, macOS and Windows PowerShell. If you already have a checkout, open its folder and skip to step 2.

```sh
git clone https://github.com/uzuz3737/AIO-Karaoke.git
cd AIO-Karaoke
```

### 2. Install the application

Choose the command for your system. The examples use `--local-tools` to keep all four tools in this folder. Omit the flag to reuse compatible tools already on PATH. Add `--ml` for native MelBand vocal separation. The base install supports playback of prepared songs and separately installed UVR 6.

**Linux and macOS**

```bash
python3 karaoke.py install --local-tools
```

**Windows PowerShell**

```powershell
py -3.12 karaoke.py install --local-tools
```

### 3. Check the installation

**Linux and macOS**

```bash
python3 karaoke.py doctor
```

**Windows PowerShell**

```powershell
py -3.12 karaoke.py doctor
```

Look for `Python environment True` and `Static UI True`. UVR 6 is optional. To repair just the tools, run `python3 karaoke.py doctor --fix --local-tools` or `py -3.12 karaoke.py doctor --fix --local-tools` on Windows. This leaves the application build, songs and playlists alone.

### 4. Start the studio

For later launches, run just this step from the project folder.

**Linux and macOS**

```bash
python3 karaoke.py start --open
```

**Windows PowerShell**

```powershell
py -3.12 karaoke.py start --open
```

The studio opens at [127.0.0.1:8000](http://127.0.0.1:8000) on the computer running the command. Omit `--open` on a headless machine. Keep the terminal open while using the studio. Press Ctrl+C to stop it.

**Shortcut after cloning** — `python3 karaoke.py setup --local-tools --open` combines steps 2–4. On Windows use `py -3.12 karaoke.py setup --local-tools --open`. See [ARGS.md](ARGS.md) for all commands, flags and defaults.

### Trusted network access

The studio has **no login**. Anyone who can reach it can view, change or delete library entries. Use a trusted network and keep the port off the public internet.

For a headless server, run the following command to listen on all IPv4 interfaces. To limit access to one interface, replace `0.0.0.0` with that interface’s IP address.

```bash
python3 karaoke.py start --host 0.0.0.0 --port 8000
```

From a second device, open the server’s actual address, for example `http://192.168.1.10:8000`. You can also pass `--host` to `setup`. Omitting it on the next launch restores the local default.

### Project folders

| Folder | Contents |
| --- | --- |
| `runtime/<platform>/node/` | Node.js and npm from the Node.js distribution |
| `runtime/<platform>/media/` | FFmpeg and FFprobe from the third-party `@seankit` packages on npm |
| `runtime/cache/` | pip and npm download caches and default ML caches |
| `.venv/`, `node_modules/` | Python and frontend dependencies |
| `models/melband/` | Native model weights downloaded on first use |
| `models/uvr6/` | Default model folder for a CLI placed in `engines/uvr6/` |
| `storage/` | Library, playlists, settings and recordings |

The launcher looks in its platform folders first, then `runtime/bin`, then your system PATH. It checks that Node.js is version 22 or newer and that the tools can run. If a tool fails, it repairs its pair together. Local binaries are available to the launcher and its children. A separate terminal still uses its own PATH.

Automatic downloads target x64 and ARM64 Linux, macOS and Windows. On Windows ARM64 the media tools use x64 emulation. If a build is unavailable or incompatible, place compatible tools in `runtime/bin` and run `install` without `--local-tools`. Keep explicit model path overrides if you already have weights in another location.

### Separation engines

- **Native MelBand** is the default. Run `python3 karaoke.py install --ml` with Git installed. On Windows substitute `py -3.12` for `python3`. The first inference may download weights. Choose `auto`, `cpu` or `cuda:0` in Settings. Use `MELBAND_MODELS_DIR` to reuse a compatible model cache.
- **UVR 6** is optional. Install it and a two-stem MDX or VR model separately. Put `UVR_CLI` on PATH or in `engines/uvr6`, set `UVR_CLI` to the executable path, or set `UVR_PYTHON` to the interpreter in a UVR source installation. Use the exact name from `UVR_CLI list-models` in Settings. Select `auto` or `cpu`. `UVR_MODELS_DIR` can point at existing models. See [UVR's CLI guide](https://github.com/Anjok07/ultimatevocalremovergui/blob/master/docs/COMMAND_LINE.md). The adapter expects one vocals and one instrumental WAV at 44.1 kHz stereo. Test the CLI on your machine before a live session.

Settings changes apply to the next separation. Existing valid stems are reused. The native worker keeps its model until settings change, the worker is cancelled, or it has been idle for five minutes. UVR launches a process per song. Two jobs can prepare media concurrently with one shared inference slot. Set `KARAOKE_PIPELINE_SLOTS=1` before launching for sequential processing.

## Run a session

1. Select a ready Library recording to start playback. Choose **+ Queue** to append or **Play next** to put a song first. **Up next** lets you start the queue, drag songs or use arrows, assign singers, shuffle, repeat, and set a countdown.
2. Save the current song and upcoming songs as a playlist. **Play playlist** replaces the lineup. **Append** adds it to the end. The host queue, history and playlists live in `storage/playback.json`. Reloading restores the selected song paused at the beginning. Use one host tab to avoid conflicting updates.
3. Switch between Karaoke, Original and Vocals or raise Guide for a partial vocal mix. Space toggles playback, M switches mixes and F toggles fullscreen. Select **TV display** for a muted second window, move it to the TV, then double-click for fullscreen. Audio stays in the studio. Browser autoplay rules and buffering can delay transitions.
4. **Processing** reports elapsed time, model, device setting, estimated chunks, speed and remaining inference time when available. UVR shows an indeterminate bar during separation. CPU, RAM, storage and optional NVIDIA readings describe the server.

## Move a library

Stop the server and copy the whole `storage/` folder, including the database and any SQLite sidecars, along with your source checkout. Include `models/` to reuse your weights. Exclude `.venv`, `.next`, `out`, `node_modules`, `runtime/` and machine-specific engines. Run step 2 again in the new folder.

Managed media paths are relative in SQLite and recording metadata. The API resolves them against `STORAGE_DIR`. On startup, legacy SQLite paths matching existing recording files are converted after backing up the database and affected metadata in `storage/backups`. External files registered via `local_audio_path` keep their original paths and must remain available separately. If you override `DATABASE_URL`, move that database separately too.

## Development

Activate `.venv` and run `uvicorn app.main:app --app-dir backend --reload --port 8000`. In another terminal run `npm run dev` and open [the development interface](http://localhost:3000). Keep `NEXT_PUBLIC_API_URL` unset for same-origin production builds. The launcher reads backend configuration from the process environment. See `.env.example`.

## YouTube permission

Search only retrieves public metadata; it does not download video or audio. Processing a YouTube recording requires `allow_download=true`, and the dashboard asks for explicit confirmation before acquiring video and audio. Only download recordings you own, have permission to use, or are otherwise legally permitted to acquire. Do not use this integration to bypass YouTube restrictions or bot checks. Existing audio-only sources use the audio fallback player.

## API

- `GET /api/playback` and `PUT /api/playback` — read or update the lineup with a revision check.
- `GET /api/settings/resources` — server utilization.
- `GET /api/search?q=` — metadata search or URL metadata.
- `POST /api/recordings` — save a selected YouTube recording or an existing local audio file.
- `GET /api/recordings`, `GET /api/recordings/{id}`.
- `GET /api/recordings/{id}/audio/{normalized|vocals|instrumental}` — stream a recording's stored WAV.
- `GET /api/recordings/{id}/video` — stream a stored source only when it contains a video stream.
- `POST /api/recordings/{id}/process` — submit processing; body `{"allow_download": true}` when downloading is permitted.
- `POST /api/jobs` — legacy local test job or a recording job.
- `GET /api/jobs`, `GET /api/jobs/{id}`.
- `POST /api/jobs/{id}/cancel`, `POST /api/jobs/{id}/retry`.
- `DELETE /api/jobs/finished?confirm=true` — delete only completed, failed, and cancelled jobs.
- `GET /api/settings` — saved model/device preferences and installed versions.
- `PUT /api/settings` — save `{"model_name": "melband-roformer-kim-vocals", "device": "auto"}` for the next separation.
- `WS /api/jobs/{id}/progress`.

Storage uses `storage/recordings/{recording_id}/source`, `normalized`, `vocals`, `instrumentals`, `temporary`, and `metadata.json`. Settings are stored in `storage/settings.json`.

## Tests

```bash
cd backend
python -m pytest -q
```

*(Activate `.venv` first, or invoke `.venv/Scripts/python.exe -m pytest -q` on Windows.)*

Ordinary tests use temporary SQLite/storage and a tiny generated WAV fixture. They test URL validation, metadata mapping, FFmpeg normalization, storage paths, job transitions, cancellation, failed downloads, failed separation, retry, and successful separation with a mocked separation backend. They do not download YouTube videos or model weights.

Frontend checks:

```bash
npm run typecheck
npm run build
```

### Manual real-model test

After installing `requirements-ml.txt` and ensuring enough disk space:

```bash
MELBAND_DEVICE=cuda:0 python scripts/test_real_separation.py
```

Use `MELBAND_DEVICE=cpu` for CPU. This opt-in test generates a small local fixture, runs the actual session, and probes both output stems. It may download the checkpoint on first use.

## Later phases

Lyrics/ASR, alignment engines, synced lyric display, and manual correction remain separate later milestones. No Celery, Redis, PostgreSQL, Docker, or cloud service is required.
