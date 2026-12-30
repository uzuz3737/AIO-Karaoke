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

Choose the command for your system. The examples use `--local-tools` to keep all four tools in this folder. Omit the flag to reuse compatible tools already on PATH. Setup includes UVR 6 and a two-stem model by default. Allow several GB for the engine, packages and caches. Use `--no-uvr` to skip this step for playback only. Add `--ml` to install the optional MelBand engine.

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

Look for `Python environment True` and `Static UI True`. Check the UVR 6 location and the model directory. To repair just the tools, run `python3 karaoke.py doctor --fix --local-tools` or `py -3.12 karaoke.py doctor --fix --local-tools` on Windows. This leaves the application build, songs and playlists alone.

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
| `models/asr/` | Optional faster-whisper model cache |
| `models/melband/` | Native model weights downloaded on first use |
| `engines/uvr6/.venv/` | Standard UVR 6 Python environment |
| `engines/uvr6/.venv-cuda/` | Optional NVIDIA CUDA 12.8 environment |
| `models/uvr6/MDX_Net_Models/` | Managed Inst HQ 5 and optional Inst HQ 4 weights |
| `runtime/uvr6/` | Managed UVR settings, logs and cache |
| `storage/` | Library, playlists, settings and recordings |

The launcher looks in its platform folders first, then `runtime/bin`, then your system PATH. It checks that Node.js is version 22 or newer and that the tools can run. If a tool fails, it repairs its pair together. Local binaries are available to the launcher and its children. A separate terminal still uses its own PATH.

Node.js and media tool downloads target x64 and ARM64 Linux, macOS and Windows. On Windows ARM64 the media tools use x64 emulation. If a build is unavailable or incompatible, place compatible tools in `runtime/bin` and run `install` without `--local-tools`. Keep explicit model path overrides if you already have weights in another location.

### Separation engines

**UVR 6 is the default for new libraries.** Both `install` and `setup` install the [UVR 6.0.3 CLI](https://github.com/Anjok07/ultimatevocalremovergui/releases/tag/v6.0.3) and the **UVR-MDX-NET Inst HQ 5** model. The launcher verifies the source archive and model checksums and checks that the CLI lists the model. The managed installer uses CPU PyTorch wheels on Linux and Windows and standard PyTorch wheels on macOS. It requires matching Python wheels for your platform. Linux x64 with Python 3.12 is the tested configuration. Use `--no-uvr` if the wheels are unavailable.

**Upgrading an existing library** preserves saved preferences and explicit MelBand settings. To switch, open **Settings → Separation**, select **UVR 6 CLI**, choose **MDX** and save. The default model name is `UVR-MDX-NET Inst HQ 5`. Select `auto` or `cpu`.

**NVIDIA GPU on x64 Linux or Windows.** First check that `nvidia-smi` sees the GPU on the machine running Karaoke. Stop the server and run these steps on that machine.

```bash
python3 karaoke.py install --uvr-gpu
python3 karaoke.py doctor
python3 karaoke.py start
```

On Windows, use `py -3.12` in place of `python3`. This installs CUDA 12.8 PyTorch and ONNX Runtime GPU in a separate project-local environment, which the launcher picks up once setup succeeds. It may take several GB. In **Settings → Separation**, choose **Auto**. The **UVR compute** diagnostic reports the device UVR detects. If it still shows CPU only, check the server’s NVIDIA driver or container GPU access. CPU remains available as a setting. Existing stems are reused, so test GPU processing with a new recording.

For a custom GPU build or an existing model library, configure `UVR_CLI` or `UVR_PYTHON` before installing and starting. Setup also recognizes a bundled `engines/uvr6/UVR_CLI` or a CLI on PATH. External installations manage their own weights. Set `UVR_MODELS_DIR` to override the model location. Use the exact two-stem model name from [UVR's list-models command](https://github.com/Anjok07/ultimatevocalremovergui/blob/v6.0.3/docs/COMMAND_LINE.md). The adapter expects one vocals and one instrumental WAV at 44.1 kHz stereo.

**MelBand** remains available through `python3 karaoke.py install --ml` with Git installed. On Windows substitute `py -3.12` for `python3`. Choose MelBand in Settings. The first inference may download weights. Use `MELBAND_MODELS_DIR` to reuse a compatible cache.

Settings changes apply to the next separation. Existing valid stems are reused. The native worker keeps its model until settings change, the worker is cancelled, or it has been idle for five minutes. UVR launches a process per song. Two jobs can prepare media concurrently with one shared inference slot. Set `KARAOKE_PIPELINE_SLOTS=1` before launching for sequential processing.

Open **Settings → Models** to browse the catalog bundled with the project-managed UVR release. Install public models and their configuration files directly into the local UVR model folders. Entries behind a publisher login link to the publisher. Download and import those files through UVR. Classic MDX, VR, compatible RoFormer and Demucs models can be selected for the next karaoke separation. UVR's model metadata and configuration determine whether an installed model produces a vocals/instrumental pair. Demucs runs with Vocals selected and exports the accompaniment as the second stem. Use specialty models in UVR desktop with `UVR_MODELS_DIR` pointing to the project’s `models/uvr6` folder. HQ 4 and HQ 5 use pinned SHA-256 checksums.

## Run a session

1. Use **Home** to pick up a session, open ready songs or find favorites. Press **Ctrl+K** or **⌘K** to search the local library as you type. Press Enter to search YouTube or resolve a link. For a local file, use **Import local file** and enter its absolute path on the server. Keep the original file in place.
2. Select **Prepare**. Confirm permission when a download is needed, then start processing. You can keep browsing and playing songs. **Processing** shows elapsed time, download speed and size, model, device setting and estimated time left when available. Managed UVR 6 reports its separation percentage when the model provides one. A moving bar without a percentage means progress is unknown. Expand **System resources** for server CPU, RAM, storage and available NVIDIA readings.
3. On a ready song, the play button starts it immediately. **Add to queue** appends it and **More actions → Play next** puts it first. Neither interrupts playback. Open **Up next** to reorder songs, assign singers, shuffle, repeat, set a countdown or skip ahead. On smaller screens the queue opens as a separate view.
4. In **Playlists**, save the current song and upcoming songs together. **Play playlist** replaces the lineup. **Append** adds it to the end. The queue, favorites, history and playlists live in `storage/playback.json`. Reloading restores the selected song paused at the beginning. Use one host tab to avoid conflicting updates.
5. Select the current song in the bottom bar to open **Stage**. **Mixer** controls the backing track, guide vocals, volume and local video timing. Mix settings last until reload. Space toggles playback, M switches mixes, F toggles fullscreen and ? opens keyboard help. Fullscreen keeps the video’s aspect ratio. Move the pointer or tap to show controls. They hide again when you stop moving. **TV display** opens a muted second window. Move it to the TV, then press F or double-click for fullscreen. Space and M also work from the TV window. Audio stays in the studio. Browser autoplay rules and buffering can delay transitions.

## Lyrics and subtitles

Open **Lyrics** on Stage or **More actions → Lyrics and subtitles** in the Library.

1. **Import / edit** accepts timed LRC, SRT and WebVTT. Paste text or open a subtitle file. Use **Edit cues** to correct individual timestamps or lines.
2. **Find lyrics** searches [LRCLIB](https://lrclib.net/docs) by title and artist and sorts timed results by closeness to the recording length. Preview and save the matching version. Search sends song metadata to LRCLIB. Some recordings may have no timed match or may use a different edit of the song.
3. **Transcribe** uses [faster-whisper](https://github.com/SYSTRAN/faster-whisper) on the prepared vocal stem. Install it with `python3 karaoke.py install --asr` and restart. Use `py -3.12` on Windows. The first job downloads the multilingual Small model into `models/asr/`. Audio is processed locally. The job runs on CPU and appears in Processing. Leave language blank to detect it, or enter a code such as `th` or `en`. Review the generated words and timing before singing.
4. **Timing offset** shifts the whole track. Positive values display lyrics later. Subtitles follow the audio position on Stage, fullscreen and TV. Press **C** to toggle subtitles in either window. **Export WebVTT** includes the saved offset.

## Move a library

Stop the server and copy the whole `storage/` folder, including the database and any SQLite sidecars, along with your source checkout. Include `models/` to reuse your weights. Exclude `.venv`, `.next`, `out`, `node_modules`, `runtime/` and machine-specific engines. Run step 2 again in the new folder.

Managed media paths are relative in SQLite and recording metadata. The API resolves them against `STORAGE_DIR`. On startup, legacy SQLite paths matching existing recording files are converted after backing up the database and affected metadata in `storage/backups`. External files registered via `local_audio_path` keep their original paths and must remain available separately. If you override `DATABASE_URL`, move that database separately too.

## Development

Activate `.venv` and run `uvicorn app.main:app --app-dir backend --reload --port 8000`. In another terminal run `npm run dev` and open [the development interface](http://localhost:3000). Keep `NEXT_PUBLIC_API_URL` unset for same-origin production builds. The launcher reads backend configuration from the process environment. See `.env.example`.

## YouTube playback and processing

Choose **YouTube** in Discover, under **More actions** in Library or on Stage to watch the original in an embedded player. This pauses karaoke and streams directly in the browser. Closing the preview unloads it. Use **Open on YouTube** if embedding is unavailable. Watching does not create a processing job or save media to the server.

When preparing an authorized YouTube source, choose **Audio and stage video (up to 1080p)** to save a browser-compatible MP4. Stage plays the saved video muted and synchronizes it to the local stems. Audio only remains the default. If compatible MP4 video is unavailable, use the embed, prepare audio only, or register a local video you already have.

For an audio-only recording that is already ready, use **More actions → Download stage video**. The job reuses the existing stems. Searches and embeds do not save media. Download only sources you have permission to acquire and use. Existing local files can be registered with `local_audio_path`.

## API

- `GET /api/playback` and `PUT /api/playback` — read or update the lineup with a revision check.
- `GET /api/settings/resources` — server utilization.
- `GET /api/search?q=` — metadata search or URL metadata.
- `POST /api/recordings` — save a selected YouTube recording or an existing local audio file.
- `GET /api/recordings`, `GET /api/recordings/{id}`.
- `GET /api/recordings/{id}/audio/{normalized|vocals|instrumental}` — stream a recording's stored WAV.
- `GET /api/recordings/{id}/lyrics` — saved cues and timing offset.
- `PUT /api/recordings/{id}/lyrics` — import timed text.
- `PATCH /api/recordings/{id}/lyrics` — set `offset_ms`.
- `GET /api/recordings/{id}/lyrics/search` — timed lyric matches via LRCLIB.
- `POST /api/recordings/{id}/lyrics/transcribe` — queue local transcription.
- `GET /api/recordings/{id}/subtitles.vtt` — export timed subtitles.
- `GET /api/recordings/{id}/video` — stream a stored source only when it contains a video stream.
- `POST /api/recordings/{id}/process` — submit processing. Set `allow_download` for permitted downloads and `download_video` to save a stage video at up to 1080p.
- `POST /api/jobs` — legacy local test job or a recording job.
- `GET /api/jobs`, `GET /api/jobs/{id}`.
- `POST /api/jobs/{id}/cancel`, `POST /api/jobs/{id}/retry`.
- `DELETE /api/jobs/finished?confirm=true` — delete only completed, failed, and cancelled jobs.
- `GET /api/settings/models` lists models and their local status. `POST /api/settings/models/{id}` installs a compatible catalog model in managed UVR 6.
- `GET /api/settings` — saved model/device preferences and installed versions.
- `PUT /api/settings` — save `{"engine": "uvr6", "method": "mdx", "model_name": "UVR-MDX-NET Inst HQ 5", "device": "auto"}` for the next separation.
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

After installing the selected engine, run from the project root on Linux or macOS.

```bash
.venv/bin/python scripts/test_real_separation.py
```

This test generates one second of silence, runs the selected engine and probes both output stems. The optional MelBand engine may download its checkpoint on first use.

## Later phases

Word-level highlighting and forced alignment of supplied lyrics are later milestones. No Celery, Redis, PostgreSQL, Docker, or cloud service is required.
