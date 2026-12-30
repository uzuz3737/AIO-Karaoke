import asyncio
import logging
import os
import shutil
import tempfile
from collections.abc import Callable
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from ..database import SessionLocal
from ..database.portable import portable
from ..models import ProcessingJob, Recording, Song
from ..services.acquisition import AcquisitionService
from ..services.asr import ASR_NAME, Transcriber
from ..services.lyrics import save_track, track_rows
from ..services.lyrics_providers import cloud_captions
from ..services.audio import CHANNELS, SAMPLE_RATE, AudioInfo, AudioService
from ..services.errors import AudioError, CancellationRequested, PipelineError, SeparationError, YouTubeError
from ..services.separation import SeparationService
from ..services.storage import atomic_write_json, ensure_recording_dirs, recording_dir
from ..services.youtube_captions import fetch_youtube_captions

UpdateCallback = Callable[..., None]
CancelCallback = Callable[[], bool]
log = logging.getLogger(__name__)


class RecordingPipeline:
    def __init__(self) -> None:
        self.acquisition = AcquisitionService()
        self.audio = AudioService()
        self.separation = SeparationService()
        self.transcriber = Transcriber()
        self._inference = asyncio.Lock()
        self._owner: int | None = None

    async def run(
        self,
        job_id: int,
        recording_id: int,
        update: UpdateCallback,
        should_cancel: CancelCallback,
    ) -> None:
        try:
            await self._run(job_id, recording_id, update, should_cancel)
        except CancellationRequested:
            update(
                job_id,
                status="cancelled",
                current_stage="cancelled",
                error_message="Cancelled by user",
            )
        except Exception as exc:
            update(
                job_id,
                status="failed",
                current_stage="failed",
                error_message=str(exc) or exc.__class__.__name__,
            )

    async def _run(
        self,
        job_id: int,
        recording_id: int,
        update: UpdateCallback,
        should_cancel: CancelCallback,
    ) -> None:
        recording, song = self._recording(recording_id)
        self._check_cancel(should_cancel)
        update(
            job_id,
            status="running",
            current_stage="validating_recording",
            progress=0,
            error_message=None,
        )
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
        if job and job.kind == "transcription":
            await self._transcribe(job, recording, update, should_cancel)
            return
        if not recording.local_audio_path and not recording.source_url:
            raise PipelineError("Recording has no source URL or local audio file")

        root = ensure_recording_dirs(recording_id)
        wants_video = bool(job and job.download_video)
        if wants_video:
            if not recording.download_allowed or not recording.source_url:
                raise PipelineError("Download permission and a YouTube source are required for stage video")
            source = await self._acquire(
                job_id, recording_id, recording.source_url, update, should_cancel, video=True,
            )
            self._update_recording(recording_id, local_audio_path=str(source))
            recording, song = self._recording(recording_id)

        final_vocals = root / "vocals" / f"{recording_id}_vocals.wav"
        final_instrumental = root / "instrumentals" / f"{recording_id}_instrumental.wav"
        if await self._valid_stems(final_vocals, final_instrumental):
            self._update_recording(
                recording_id,
                vocals_path=str(final_vocals),
                instrumental_path=str(final_instrumental),
            )
            recording, song = self._recording(recording_id)
            await self._finish(job_id, recording, song, root, update, should_cancel)
            return
        if recording.vocals_path and recording.instrumental_path:
            if await self._valid_stems(
                Path(recording.vocals_path), Path(recording.instrumental_path)
            ):
                recording, song = self._recording(recording_id)
                await self._finish(job_id, recording, song, root, update, should_cancel)
                return

        # Never write to an arbitrary legacy path after moving a library.
        normalized = root / "normalized" / f"{recording_id}.wav"
        normalized_info = await self._valid_normalized(normalized)
        source = Path(recording.local_audio_path) if recording.local_audio_path else None
        if source is not None and not source.is_file():
            source = None

        if normalized_info is None and source is None:
            if not recording.source_url:
                raise PipelineError("Recording has no downloadable source")
            if not recording.download_allowed:
                raise PipelineError(
                    "Download permission was not confirmed; resubmit with allow_download=true"
                )
            source = await self._acquire(
                job_id, recording_id, recording.source_url, update, should_cancel,
            )
            self._update_recording(recording_id, local_audio_path=str(source))
            self._check_cancel(should_cancel)

        if normalized_info is None:
            if normalized.exists():
                normalized.unlink()
            update(job_id, status="running", current_stage="normalizing_audio", progress=20)

            def normalization_progress(value: int) -> None:
                update(
                    job_id,
                    status="running",
                    current_stage="normalizing_audio",
                    progress=20 + round(value * 0.25),
                )

            normalized_info = await self.audio.normalize(
                source,
                normalized,
                normalization_progress,
                should_cancel,
            )
            self._update_recording(
                recording_id,
                normalized_path=str(normalized),
                sample_rate=normalized_info.sample_rate,
                channels=normalized_info.channels,
                duration=normalized_info.duration,
            )
        else:
            update(job_id, status="running", current_stage="normalizing_audio", progress=45)
            self._update_recording(
                recording_id,
                normalized_path=str(normalized),
                sample_rate=normalized_info.sample_rate,
                channels=normalized_info.channels,
                duration=normalized_info.duration,
            )
        self._check_cancel(should_cancel)

        # Preparation can overlap with inference on another song. Only the
        # owner may abort the single shared model or UVR process.
        if self._inference.locked():
            update(job_id, status="running", current_stage="waiting_for_model", progress=45)
        async with self._inference_slot(should_cancel):
            self._check_cancel(should_cancel)
            self._owner = job_id
            try:
                update(job_id, status="running", current_stage="separating_vocals", progress=50)
                await self._separate(
                    job_id,
                    recording_id,
                    normalized,
                    normalized_info.duration,
                    final_vocals,
                    final_instrumental,
                    update,
                    should_cancel,
                )
            finally:
                self._owner = None

        self._check_cancel(should_cancel)
        update(job_id, status="running", current_stage="saving_results", progress=90)
        self._update_recording(
            recording_id,
            normalized_path=str(normalized),
            vocals_path=str(final_vocals),
            instrumental_path=str(final_instrumental),
            sample_rate=normalized_info.sample_rate,
            channels=normalized_info.channels,
            duration=normalized_info.duration,
        )
        recording, song = self._recording(recording_id)
        if not await self._valid_stems(final_vocals, final_instrumental):
            raise SeparationError("Separated output verification failed")
        await self._finish(job_id, recording, song, root, update, should_cancel)

    async def _finish(self, job_id, recording, song, root, update, should_cancel):
        await self._save_metadata(recording, song, root)
        self._check_cancel(should_cancel)
        if recording.source_url:
            try:
                await self._import_captions(job_id, recording, update, should_cancel)
            except (YouTubeError, SQLAlchemyError):
                log.warning("Could not import YouTube captions for recording %s", recording.id)
        self._check_cancel(should_cancel)
        update(job_id, status="completed", current_stage="completed", progress=100)

    async def _import_captions(self, job_id, recording, update, should_cancel):
        with SessionLocal() as db:
            if track_rows(db, recording.id):
                return
        update(job_id, current_stage="saving_results (checking YouTube captions)", progress=96)
        track = await fetch_youtube_captions(recording.source_url)
        self._check_cancel(should_cancel)
        if track is None:
            return
        # A manual import or edit may have finished while YouTube was loading.
        with SessionLocal() as db:
            current = db.get(Recording, recording.id)
            if current and current.source_url == recording.source_url and not track_rows(db, current.id):
                save_track(db, current, track)

    async def _transcribe(self, job, recording, update, should_cancel):
        if not recording.vocals_path:
            raise PipelineError("Separate the track before transcribing its vocals.")
        source = Path(recording.vocals_path).resolve()
        if not source.is_relative_to(recording_dir(recording.id).resolve()) or not source.is_file():
            raise PipelineError("The prepared vocal stem is missing.")
        engine = job.lyrics_engine or "whisper"
        local = engine != "audioshake"
        update(job.id, current_stage="waiting_for_asr", progress=0)
        async with self._inference_slot(should_cancel) if local else nullcontext():
            self._check_cancel(should_cancel)
            if local:
                self._owner = job.id
            try:
                update(job.id, current_stage="loading_asr", progress=2)
                reference = job.lyric_reference
                if engine == "audioshake":
                    def checkpoint(task_id):
                        with SessionLocal() as db:
                            current_job = db.get(ProcessingJob, job.id)
                            if current_job:
                                current_job.cloud_task_id = task_id
                                db.commit()

                    track = await cloud_captions(
                        source, reference, job.asr_language, checkpoint, job.cloud_task_id,
                        lambda stage, value: update(job.id, current_stage=stage, progress=value),
                        lambda: self._check_cancel(should_cancel),
                    )
                else:
                    stage = "aligning_lyrics" if engine == "mfa" else "transcribing_lyrics"
                    track = await self.transcriber.run(
                        source, job.asr_language,
                        lambda value, step=stage: update(job.id, current_stage=step, progress=value),
                        should_cancel,
                        **({"engine": engine, "text": reference} if engine != "whisper" else {}),
                        **({"alignment_model": job.alignment_model} if engine == "mfa" else {}),
                    )
                self._check_cancel(should_cancel)
                with SessionLocal() as db:
                    current = db.get(Recording, recording.id)
                    if current is None:
                        raise PipelineError("Recording was deleted.")
                    if not job.replace_lyrics and track_rows(db, recording.id):
                        raise PipelineError("Saved lyrics changed. Confirm replacement from the Lyrics dialog.")
                    track.attribution = job.lyrics_attribution
                    save_track(db, current, track, model=ASR_NAME if engine == "whisper" else track.alignment_model or engine)
                update(job.id, status="completed", current_stage="completed", progress=100)
            finally:
                if local:
                    self._owner = None

    async def _acquire(self, job_id, recording_id, url, update, should_cancel, *, video=False):
        stage = "acquiring_video" if video else "acquiring_audio"

        def report(value: int, **details) -> None:
            update(
                job_id,
                status="running",
                current_stage=stage,
                progress=5 + round(value * 0.15),
                metrics=dict(phase="download", **details) if details else None,
            )

        report(0)
        download = self.acquisition.download_video if video else self.acquisition.download
        source = await asyncio.to_thread(download, url, recording_id, report, should_cancel)
        self._check_cancel(should_cancel)
        return source

    @asynccontextmanager
    async def _inference_slot(self, should_cancel):
        # Free a cancelled preparation slot even during a long inference.
        while True:
            self._check_cancel(should_cancel)
            try:
                await asyncio.wait_for(self._inference.acquire(), timeout=0.5)
                break
            except asyncio.TimeoutError:
                continue
        try:
            yield
        finally:
            self._inference.release()

    async def _separate(
        self,
        job_id: int,
        recording_id: int,
        normalized: Path,
        duration: float,
        final_vocals: Path,
        final_instrumental: Path,
        update: UpdateCallback,
        should_cancel: CancelCallback,
    ) -> None:
        root = recording_dir(recording_id)
        for stale in (root / "temporary").glob(f"job-{job_id}-*"):
            shutil.rmtree(stale, ignore_errors=True)
        with tempfile.TemporaryDirectory(prefix=f"job-{job_id}-", dir=root / "temporary") as temp:
            temp_root = Path(temp)
            input_dir = temp_root / "input"
            output_dir = temp_root / "output"
            input_dir.mkdir()
            output_dir.mkdir()
            target = input_dir / "mixture.wav"
            try:
                os.link(normalized, target)
            except OSError:
                await asyncio.to_thread(shutil.copyfile, normalized, target)
            self._check_cancel(should_cancel)
            started = asyncio.get_running_loop().time()

            def format_separation_stage(info: dict) -> tuple[str, int]:
                phase = info.get("phase")
                percent = info.get("percent")
                progress = (
                    50 + round((percent / 100) * 40) if isinstance(percent, (int, float)) else 50
                )
                progress = max(50, min(89, progress))
                if phase == "loading_model":
                    return "loading_model", 50
                if phase == "writing_stems":
                    return "separating_vocals (writing stems)", 89
                return "separating_vocals", progress

            def separation_progress(info: dict) -> None:
                stage, progress = format_separation_stage(info)
                metrics = dict(
                    info,
                    engine=getattr(self.separation, "engine", "native"),
                    device=getattr(self.separation, "device", "auto"),
                    model=self.separation.model_name,
                    inference_seconds=round(asyncio.get_running_loop().time() - started, 2),
                )
                update(
                    job_id,
                    status="running",
                    current_stage=stage,
                    progress=progress,
                    metrics=metrics,
                )

            manifest = await self.separation.separate(
                input_dir, output_dir, on_progress=separation_progress
            )
            self._check_cancel(should_cancel)
            stems = self._manifest_stems(manifest)
            for stem in stems.values():
                info = await self.audio.probe(stem)
                if abs(info.duration - duration) > 0.25:
                    raise SeparationError("Separated audio length differs from the input")
                if info.sample_rate != SAMPLE_RATE or info.channels != CHANNELS:
                    raise SeparationError(
                        f"Separated stem has unexpected format: {info.sample_rate} Hz, "
                        f"{info.channels} channels"
                    )
            for stem_name, final_path in (
                ("vocals", final_vocals),
                ("instrumental", final_instrumental),
            ):
                os.replace(stems[stem_name], final_path)
            self._update_recording(
                recording_id,
                vocals_path=str(final_vocals),
                instrumental_path=str(final_instrumental),
                model_name=self.separation.model_name,
                model_version=self.separation.model_version,
            )
            update(job_id, status="running", current_stage="saving_results", progress=90)

    @staticmethod
    def _manifest_stems(manifest: list[dict[str, str]]) -> dict[str, Path]:
        stems: dict[str, Path] = {}
        for entry in manifest:
            name = str(entry.get("output_id", "")).lower()
            if name in {"vocals", "instrumental"} and entry.get("output_path"):
                path = Path(entry["output_path"])
                if path.is_file() and path.stat().st_size > 0:
                    stems[name] = path
        if set(stems) != {"vocals", "instrumental"}:
            raise SeparationError("Model did not produce both vocal and instrumental outputs")
        return stems

    async def _valid_normalized(self, path: Path) -> AudioInfo | None:
        try:
            info = await self.audio.probe(path)
            if info.sample_rate == SAMPLE_RATE and info.channels == CHANNELS:
                return info
        except AudioError:
            pass
        return None

    async def _valid_stem(self, path: Path) -> bool:
        try:
            info = await self.audio.probe(path)
            return info.sample_rate == SAMPLE_RATE and info.channels == CHANNELS
        except AudioError:
            return False

    async def _valid_stems(self, vocals: Path, instrumental: Path) -> bool:
        return await self._valid_stem(vocals) and await self._valid_stem(instrumental)

    async def _save_metadata(self, recording: Recording, song: Song, root: Path) -> None:
        atomic_write_json(
            root / "metadata.json",
            {
                "recording_id": recording.id,
                "title": song.title,
                "artist": song.artist,
                "source_url": recording.source_url,
                "duration": recording.duration,
                "sample_rate": recording.sample_rate,
                "channels": recording.channels,
                "normalized": portable(recording.normalized_path),
                "vocals": portable(recording.vocals_path),
                "instrumental": portable(recording.instrumental_path),
                "model_name": recording.model_name,
                "model_version": recording.model_version,
            },
        )

    @staticmethod
    def _recording(recording_id: int) -> tuple[Recording, Song]:
        with SessionLocal() as db:
            recording = db.get(Recording, recording_id)
            if recording is None:
                raise PipelineError("Recording not found")
            song = db.get(Song, recording.song_id)
            if song is None:
                raise PipelineError("Recording song metadata is missing")
            return recording, song

    @staticmethod
    def _update_recording(recording_id: int, **changes: object) -> None:
        with SessionLocal() as db:
            recording = db.get(Recording, recording_id)
            if recording is None:
                raise PipelineError("Recording not found")
            for key, value in changes.items():
                setattr(recording, key, value)
            db.commit()

    @staticmethod
    def _check_cancel(should_cancel: CancelCallback) -> None:
        if should_cancel():
            raise CancellationRequested("Cancelled by user")

    async def abort(self, job_id: int) -> None:
        if self._owner != job_id:
            return
        if self.transcriber.process is not None:
            await self.transcriber.cancel()
            return
        cancel_active = getattr(self.separation, "cancel_active", None)
        if cancel_active is not None:
            await cancel_active()

    async def close(self) -> None:
        await self.separation.close()
