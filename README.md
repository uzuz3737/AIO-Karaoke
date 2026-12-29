# AIO Karaoke — local-first karaoke workspace

Next.js/TypeScript frontend, FastAPI backend, SQLAlchemy/SQLite, local storage, and a persistent single-process background queue.

## Capabilities

- **Discover**: Metadata-only YouTube search by title/artist or pasted video URL using `yt-dlp`, duplicate recording reuse, explicit download permission confirmation before video/audio acquisition, and quick workspace stats.
- **Studio Library**: Filterable recording list paired with a single dedicated Studio Stage player supporting seamless **Full V+I**, **Instrumental** (karaoke), and **Vocals** (guide) stem switching, custom seek/volume controls, keyboard shortcuts (`Space` play/pause, `M` toggle Instrumental/Full), and blurred artwork audio-only fallback.
- **Processing Queue**: Real-time WebSocket progress for active jobs, 5-stage pipeline stepper (`Validate → Acquire → Normalize → Separate → Save`), `All` / `Active` / `Finished` filters, cancellation, retry, restart recovery, and inline-confirmed clearing of finished jobs.
- **Settings**: Model and compute device presets (`auto`, `cpu`, `cuda:0`), confirmed finished-job cleanup, and grouped runtime/library diagnostics.
- **Pipeline**: `yt-dlp` download progress with partial-file cleanup and source reuse, FFmpeg normalization to 44,100 Hz stereo float WAV with FFprobe verification, reusable single-process `MelBandRoformerSession` vocal separation, atomic output handling, and per-recording `metadata.json`.

The original no-recording `POST /api/jobs` local test job remains available for Phase 1 compatibility. Recording jobs use the real pipeline.

## Prerequisites

- **Node.js 20+** and `npm`
- **Python 3.11+**
- **FFmpeg** and **FFprobe** on `PATH`
- **Git** (required only when installing `backend/requirements-ml.txt`, which pulls `melband-roformer-infer` from GitHub)
- Optional: **NVIDIA GPU + CUDA** drivers for fast vocal separation (falls back to CPU)

## Install

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
npm install
python scripts/check_environment.py
```

### macOS / Linux (or Git Bash on Windows)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
npm install
python scripts/check_environment.py
```

*(On Git Bash for Windows, activate with `. .venv/Scripts/activate`.)*

### Optional real separation dependency

The base install does **not** install PyTorch or download model weights. For real vocal separation, install:

```bash
python -m pip install -r backend/requirements-ml.txt
```

The default model is `melband-roformer-kim-vocals`. Its first use downloads and SHA-256-verifies a roughly **913 MB** checkpoint into `~/.cache/melband-roformer-infer/`. Ensure enough disk space and network access.

- Set `MELBAND_DEVICE=auto` (default CUDA/CPU selection), `cpu`, or `cuda:0`.
- Set `MELBAND_MODELS_DIR` to point to an existing model cache directory.
- No model weights or downloaded songs are committed to git.

## Start locally

Use **one Uvicorn worker** for the local queue (the queue state is single-process). Optional environment variables are documented in `.env.example`.

### Production mode (recommended for daily use or deployment)

Build the frontend once:

```bash
npm run build
```

Terminal 1 — backend:

```bash
uvicorn app.main:app --app-dir backend --port 8000
```

Terminal 2 — frontend:

```bash
npm run start
```

### Development mode

Terminal 1 — backend:

```bash
uvicorn app.main:app --app-dir backend --reload --port 8000
```

Terminal 2 — frontend:

```bash
npm run dev
```

Open `http://localhost:3000` (API docs at `http://localhost:8000/docs`).

## Deploy to another machine

### Copy the project

Clone via Git or zip the project, **excluding** generated/machine-specific folders:

- `.venv/`
- `node_modules/`
- `.next/`
- `storage/` *(include only if you want to migrate existing recordings and the SQLite database)*
- `models/` *(optional — see model cache tip below)*

Then run the [Install](#install) and [Production mode](#production-mode-recommended-for-daily-use-or-deployment) steps on the target machine.

### Skip re-downloading the model checkpoint

Copy `~/.cache/melband-roformer-infer/` from the source machine to the same location on the target machine, or copy it to any folder and set `MELBAND_MODELS_DIR` to that absolute path.

### Host on one machine and access over LAN

The default configuration assumes `localhost`. To open the app from another device on the same network (for example, host IP `192.168.1.50`):

1. **Allow the host frontend origin in CORS** (`backend/app/main.py`): add `"http://192.168.1.50:3000"` to `allow_origins` alongside the existing localhost entries.
2. **Set `NEXT_PUBLIC_API_URL` before building**: create `.env.local` in the project root:
   ```env
   NEXT_PUBLIC_API_URL=http://192.168.1.50:8000
   ```
   Because `NEXT_PUBLIC_*` variables are baked in at build time, run `npm run build` after creating or changing `.env.local`.
3. **Bind both servers to `0.0.0.0`** and allow ports `3000` and `8000` through the host firewall:
   ```bash
   uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
   npm run start -- -H 0.0.0.0 -p 3000
   ```

## YouTube permission

Search only retrieves public metadata; it does not download video or audio. Processing a YouTube recording requires `allow_download=true`, and the dashboard asks for explicit confirmation before acquiring video and audio. Only download recordings you own, have permission to use, or are otherwise legally permitted to acquire. Do not use this integration to bypass YouTube restrictions or bot checks. Existing audio-only sources use the audio fallback player.

## API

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
- `PUT /api/settings` — save `{"model_name": "melband-roformer-kim-vocals", "device": "auto"}` for the next backend start.
- `WS /api/jobs/{id}/progress`.

Storage uses `storage/recordings/{recording_id}/source`, `normalized`, `vocals`, `instrumentals`, `temporary`, and `metadata.json`. Settings are stored in `storage/settings.json`; model and device changes require a backend restart.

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
