# AIO Karaoke

A local karaoke studio for Linux, Windows and macOS. FastAPI serves the exported Next.js interface, media, WebSockets and SQLite API on one port, bound to localhost by default. Run one server process per library.

## Quick start

Start with Git access to the private repository and Python 3.12 or an updated Python 3.11 with the standard `venv` module. The launcher can bootstrap pip inside `.venv` when Python lacks `ensurepip`.

Setup installs the core Python service and builds the frontend with Node.js. It downloads Node.js and npm into the project when a compatible installation is unavailable. Python dependencies use uv when available. Setup can install a project-local copy of uv and falls back to pip if uv cannot install the packages. No administrator access or permanent PATH change is needed.

### 1. Clone the repository

Run each command from the folder where you want to keep the project. Sign in to GitHub if Git prompts you.

```sh
git clone https://github.com/uzuz3737/AIO-Karaoke.git
cd AIO-Karaoke
```

### 2. Open the studio

**Linux and macOS**

```bash
./run-webui.sh
```

**Windows PowerShell**

```powershell
.\run-webui.bat
```

On Windows you can also double-click `run-webui.bat`. Both launchers detect Python, run setup on first use, and open the studio in the browser. Keep the terminal open while the studio is running.

To update an existing installation, double-click `update.bat` on Windows or run `./update.sh` on Linux or macOS. The updater fast-forwards the current Git branch from its upstream, updates the core Python packages, rebuilds the frontend, and exits. It skips the pull when the checkout has local edits or no upstream. Stop the running server before updating, then use `run-webui` when you want to start it again.

On a headless server, start setup with `python3 karaoke.py setup` and open the printed address from a browser. For later launches, use `python3 karaoke.py start` or `py -3.12 karaoke.py start`.

### 3. Choose components in the browser

**Set up Karaoke** opens the first time you visit the studio. Select **FFmpeg** and **UVR 6** to prepare songs. Choose **UVR 6 for NVIDIA** if your Linux or Windows server has a compatible NVIDIA GPU, or add **Lyric transcription** for local ASR. You can skip the downloads and use the library as-is.

Use **Settings → Components** to install or remove managed copies later. Both screens show the active step, elapsed time and archive download size when known. The server keeps your library, prepared stems, lyrics and cached models. Existing system tools and externally configured engines stay available. Component changes wait for processing jobs to finish.

For headless, scripted or legacy setups, see the optional flags in [ARGS.md](ARGS.md). Use `python3 karaoke.py doctor` to inspect the install, or `doctor --fix` to repair the local toolchain.

## Trusted network access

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
| `runtime/cache/` | uv, pip and npm download caches and default ML caches |
| `runtime/uv/.venv/` | Project-local copy of uv when installed by setup |
| `.venv/`, `node_modules/` | Python and frontend dependencies |
| `engines/asr/.venv/` | Isolated faster-whisper runtime |
| `engines/asr-cuda/` | Optional NVIDIA CUDA libraries for faster-whisper |
| `models/asr/` | Optional faster-whisper model cache |
| `models/melband/` | Native model weights downloaded on first use |
| `engines/uvr6/.venv/` | Standard UVR 6 Python environment |
| `engines/uvr6/.venv-cuda/` | Optional NVIDIA CUDA 12.8 environment |
| `models/uvr6/MDX_Net_Models/` | Managed Inst HQ 5 and optional Inst HQ 4 weights |
| `runtime/uvr6/` | Managed UVR settings, logs and cache |
| `storage/` | Library, playlists, settings and recordings |

The launcher looks in its platform folders first, then `runtime/bin`, then your system PATH. It checks that Node.js is version 22 or newer and that the tools can run. If a tool fails, it repairs its pair together. Local binaries are available to the launcher and its children. A separate terminal still uses its own PATH.

Node.js and media tool downloads target x64 and ARM64 Linux, macOS and Windows. On Windows ARM64 the media tools use x64 emulation. If a build is unavailable or incompatible, place compatible tools in `runtime/bin`. Keep explicit model path overrides if you already have weights in another location.

### Separation engines

**UVR 6 is the default for new libraries.** Choosing UVR 6 in first setup or Settings installs the [UVR 6.0.3 CLI](https://github.com/Anjok07/ultimatevocalremovergui/releases/tag/v6.0.3) and the **UVR-MDX-NET Inst HQ 5** model. The launcher verifies the source archive and model checksums and checks that the CLI lists the model. The managed installer uses CPU PyTorch wheels on Linux and Windows and standard PyTorch wheels on macOS. It requires matching Python wheels for your platform. Linux x64 with Python 3.12 is the tested configuration. You can use playback while leaving UVR uninstalled.

**Upgrading an existing library** preserves saved preferences and explicit MelBand settings. To switch, open **Settings → Separation**, select **UVR 6 CLI**, choose **MDX** and save. The default model name is `UVR-MDX-NET Inst HQ 5`. Select `auto` or `cpu`.

**NVIDIA GPU on x64 Linux or Windows.** Check that `nvidia-smi` sees the GPU on the server. Install **UVR 6 for NVIDIA** in Components, then select **Auto** under **Settings → Separation**. The managed CUDA environment takes precedence over the standard environment. Removing it makes the studio use the available standard or external engine again. For headless installs, use `python3 karaoke.py install --uvr-gpu`.

For a custom GPU build or an existing model library, configure `UVR_CLI` or `UVR_PYTHON` before installing and starting. Setup also recognizes a bundled `engines/uvr6/UVR_CLI` or a CLI on PATH. External installations manage their own weights. Set `UVR_MODELS_DIR` to override the model location. Use the exact two-stem model name from [UVR's list-models command](https://github.com/Anjok07/ultimatevocalremovergui/blob/v6.0.3/docs/COMMAND_LINE.md). The adapter expects one vocals and one instrumental WAV at 44.1 kHz stereo.

**MelBand** remains available through `python3 karaoke.py install --ml` with Git installed. On Windows substitute `py -3.12` for `python3`. Choose MelBand in Settings. The first inference may download weights. Use `MELBAND_MODELS_DIR` to reuse a compatible cache.

Settings changes apply to the next separation. Existing valid stems are reused. The native worker keeps its model until settings change, the worker is cancelled, or it has been idle for five minutes. UVR launches a process per song. Two jobs can prepare media concurrently with one shared inference slot. Set `KARAOKE_PIPELINE_SLOTS=1` before launching for sequential processing.

Open **Settings → Models** to filter by download status and follow file size, speed and ETA during a download. Browse the catalog bundled with the project-managed UVR release. Install public models and their configuration files directly into the local UVR model folders. Entries behind a publisher login link to the publisher. Download and import those files through UVR. Classic MDX, VR, compatible RoFormer and Demucs models can be selected for the next karaoke separation. UVR's model metadata and configuration determine whether an installed model produces a vocals/instrumental pair. Demucs runs with Vocals selected and exports the accompaniment as the second stem. Use specialty models in UVR desktop with `UVR_MODELS_DIR` pointing to the project’s `models/uvr6` folder. HQ 4 and HQ 5 use pinned SHA-256 checksums.

## Run a session

1. Use **Home** to pick up a session, open ready songs or find favorites. Press **Ctrl+K** or **⌘K** to search the local library as you type. Press Enter to search YouTube or resolve a link. For a local file, use **Import local file** and enter its absolute path on the server. Keep the original file in place.
2. Select **Prepare**. Choose **Download audio and process** or **Download video and process** for a recording you have permission to save. For a local file, choose **Process recording**. You can keep browsing and playing songs. **Processing** shows elapsed time, download speed and size, model, device setting and estimated time left when available. Managed UVR 6 reports its separation percentage when the model provides one. A moving bar without a percentage means progress is unknown. Expand **System resources** for server CPU, RAM, storage and available NVIDIA readings.
3. On a ready song, the play button starts it immediately. **Add to queue** appends it and **More actions → Play next** puts it first. Neither interrupts playback. Open **Up next** to reorder songs, assign singers, shuffle, repeat, set a countdown or skip ahead. On smaller screens the queue opens as a separate view.
4. In **Playlists**, save the current song and upcoming songs together. **Play playlist** replaces the lineup. **Append** adds it to the end. The queue, favorites, history and playlists live in `storage/playback.json`. Reloading restores the selected song paused at the beginning. Use one host tab to avoid conflicting updates.
5. Select the current song in the bottom bar to open **Stage**. **Mixer** controls the backing track, guide vocals, volume and local video timing. Mix settings last until reload. Space toggles playback, M switches mixes, F toggles fullscreen and ? opens keyboard help. Fullscreen keeps the video’s aspect ratio. Move the pointer or tap to show controls. They hide again when you stop moving. **TV display** opens a muted second window. Move it to the TV, then press F or double-click for fullscreen. Space and M also work from the TV window. Audio stays in the studio. Browser autoplay rules and buffering can delay transitions.

## Lyrics and subtitles

Open **Lyrics** on Stage or **More actions → Lyrics and subtitles** in the Library.

Preparing a YouTube recording checks for captions and keeps any subtitles already saved. To choose a different track, use **Import / edit → YouTube captions**, then select the language. The picker distinguishes creator captions from auto-captions.

- **Import / edit** accepts timed LRC, SRT and WebVTT. Paste text or open a subtitle file. Use **Edit cues** to adjust individual timestamps or lines.
- **Align lyrics** takes one lyric line per cue on the recording’s vocal stem. Include repeated choruses. Install **Local lyric alignment** from **Settings → Components**, then choose a language or accent in **Alignment model**. Montreal Forced Aligner downloads the chosen model and pronunciation dictionary on first use. The catalog includes Thai, Japanese, Mandarin, Korean, and regional choices for English, Spanish, Portuguese and Vietnamese. Review the lines the aligner could not match.
- For mixed-language songs, choose **Auto-detect by section** in **Alignment model**. Install both **Local lyric alignment** and **Lyric transcription** from **Settings → Components**. Put language changes on separate lines. Karaoke uses faster-whisper to find the supplied lyrics and picks a local alignment model for each supported section. For other languages it keeps your supplied text and uses the recognized word timings where it finds a close match. **Preview & timing** reports estimated timings and lines that need review.
- **Fast timing (estimated)** uses only **Lyric transcription** to time the supplied lyrics. It skips the Montreal Forced Aligner pass and flags the estimated lines for review.
- **Transcribe** offers local faster-whisper Small and Large v3 with estimated word timing. Install **Lyric transcription** and leave **Language code** blank to detect language changes. Install **Qwen3 singing transcription** separately for another local draft option with phrase timing. Model weights download on first use.
- Whisper automatically uses a supported NVIDIA GPU with compatible CUDA libraries on Linux or Windows. It can reuse the **UVR 6 for NVIDIA** runtime. If the libraries are missing, install **Whisper for NVIDIA** in **Settings → Components**. On Apple Silicon, Whisper can use CTranslate2’s experimental Metal backend when available. Processing shows the device and retries on CPU after GPU failures. Set `KARAOKE_WHISPER_DEVICE=cpu` to force CPU. In **Auto-detect by section**, Whisper can use the GPU for section detection and MFA runs the final alignment on CPU.
- Use **Fetch lyrics** inside **Align lyrics** to search LRCLIB by song and artist. Review the recording match and choose **Use these lyrics** to fill the editable alignment draft.
- Set `KARAOKE_MUSIXMATCH_API_KEY` on the server to add Musixmatch as a source in **Fetch lyrics**. Use a Musixmatch plan that permits full text, storage and display in your app. Check the matched artist and song before using the lyric sheet.
- Set `KARAOKE_AUDIOSHAKE_API_KEY` on the server to enable optional cloud alignment or transcription. **Send to AudioShake** uploads the prepared vocal stem and any supplied lyrics and can use paid credits. Cancelling in Karaoke stops local tracking. An already submitted task can continue on AudioShake.
- **Preview & timing** lets you play the prepared audio or select a cue to jump to its timestamp. Shift the whole track in 100 ms steps or enter an exact **Timing offset**. Positive values display lyrics later. Select **Save timing** to apply the offset to Stage, fullscreen, TV, and WebVTT exports. Press **C** to toggle subtitles on Stage.
- Word timing from local alignment or faster-whisper drives blue highlights on Stage, fullscreen, TV, and in the Lyrics preview. Right-to-left words fill from the right. Re-align or transcribe older tracks to add word timing. Lyrics with line timestamps display one line at a time.

## Move a library

Stop the server and copy the whole `storage/` folder, including the database and any SQLite sidecars, along with your source checkout. Include `models/` to reuse your weights. Exclude `.venv`, `.next`, `out`, `node_modules`, `runtime/` and machine-specific engines. Run setup in the new folder and reinstall the optional components you need.

Managed media paths are relative in SQLite and recording metadata. The API resolves them against `STORAGE_DIR`. On startup, legacy SQLite paths matching existing recording files are converted after backing up the database and affected metadata in `storage/backups`. External files registered via `local_audio_path` keep their original paths and must remain available separately. If you override `DATABASE_URL`, move that database separately too.

## Development

Activate `.venv` and run `uvicorn app.main:app --app-dir backend --reload --port 8000`. In another terminal run `npm run dev` and open [the development interface](http://localhost:3000). Keep `NEXT_PUBLIC_API_URL` unset for same-origin production builds. The launcher reads backend configuration from the process environment. See `.env.example`.

## YouTube playback and processing

When preparing an authorized YouTube source, choose **Audio and stage video (up to 1080p)** to save a browser-compatible MP4. Stage plays the saved video muted and synchronizes it to the local stems. Audio only remains the default. If compatible MP4 video is unavailable, prepare audio only or register a local video you already have.

For an audio-only recording that is already ready, use **More actions → Download stage video**. The job reuses the existing stems. Searching YouTube only retrieves recording metadata. Download only sources you have permission to acquire and use. Existing local files can be registered with `local_audio_path`.

## API

- `GET /api/components` reads first-run state, component status and installation progress.
- `POST /api/components/operations` installs or removes the selected managed components.
- `PUT /api/components/setup` marks first setup complete.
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
- `GET /api/recordings/{id}/lyrics/reference` — lyric text matches for alignment.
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
