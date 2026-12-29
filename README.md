# AIO Karaoke

A local karaoke studio for Linux, Windows and macOS. FastAPI serves the exported Next.js interface, media, WebSockets and SQLite API on one loopback port. Run one server process per library.

## Quick start

Start with Python 3.11 or 3.12 including venv, Node.js 22+ with npm, FFmpeg and FFprobe. The launcher also looks for FFmpeg tools in `runtime/bin`. On Ubuntu, install the venv package matching your Python version. The source installation builds the interface once and needs internet access. Daily playback works without a Node.js server.

Git needs access to this private GitHub repository. Sign in with your Git credential manager if prompted. From the folder where you want to keep the project, run the command for your system. It clones the repository, creates a Python environment, installs dependencies, builds the interface, checks the environment and opens the local studio.

**Linux and macOS**

```bash
git clone https://github.com/uzuz3737/AIO-Karaoke.git && cd AIO-Karaoke && python3 karaoke.py setup --open
```

**Windows PowerShell**

```powershell
git clone https://github.com/uzuz3737/AIO-Karaoke.git; if ($?) { py -3.12 .\AIO-Karaoke\karaoke.py setup --open }
```

Add `--ml` after `setup` for native vocal separation. The base install supports playback of prepared tracks and separately installed UVR 6. On a headless machine, omit `--open`. The studio listens on [127.0.0.1:8000](http://127.0.0.1:8000) on the computer running the command. Use Ctrl+C to stop.

### Existing checkout

Run these commands inside `AIO-Karaoke`. On Windows, replace `python3` with `py -3.12`.

| Task | Command |
| --- | --- |
| Install and launch with native separation | `python3 karaoke.py setup --ml --open` |
| Start again without reinstalling | `python3 karaoke.py start --open` |
| Start on another port | `python3 karaoke.py start --port 8100 --open` |
| Install without starting | `python3 karaoke.py install` |
| Check dependencies | `python3 karaoke.py doctor` |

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

Stop the server and copy the whole `storage/` folder, including the database and any SQLite sidecars, along with your source checkout. Reinstall in a clean directory on the destination. Exclude `.venv`, `.next`, `out`, `node_modules` and machine-specific binaries. Copy the model cache separately if needed.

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
