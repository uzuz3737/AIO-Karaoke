import asyncio
import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from collections.abc import Callable
from uuid import uuid4

from .errors import AudioError, CancellationRequested

SAMPLE_RATE = 44100
CHANNELS = 2


@dataclass(frozen=True)
class AudioInfo:
    duration: float
    sample_rate: int
    channels: int
    codec_name: str


class AudioService:
    async def probe(self, path: Path) -> AudioInfo:
        ffprobe = shutil.which("ffprobe")
        if not ffprobe:
            raise AudioError("ffprobe is not available; install FFmpeg and ensure it is on PATH")
        if not path.is_file() or path.stat().st_size == 0:
            raise AudioError(f"Audio file is missing or empty: {path}")
        process = await asyncio.create_subprocess_exec(
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_name,codec_type,sample_rate,channels",
            "-of",
            "json",
            str(path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        if process.returncode != 0:
            message = stderr.decode(errors="replace").strip()
            raise AudioError(f"FFprobe could not read {path.name}: {message}")
        try:
            data = json.loads(stdout)
            stream = next(
                item for item in data.get("streams", []) if item.get("codec_type") == "audio"
            )
            duration = float(data["format"]["duration"])
            info = AudioInfo(
                duration=duration,
                sample_rate=int(stream["sample_rate"]),
                channels=int(stream["channels"]),
                codec_name=str(stream["codec_name"]),
            )
        except (KeyError, StopIteration, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise AudioError(f"FFprobe returned incomplete audio metadata for {path.name}") from exc
        if info.duration <= 0:
            raise AudioError(f"Audio file has no playable duration: {path.name}")
        return info

    async def has_video_stream(self, path: Path) -> bool:
        ffprobe = shutil.which("ffprobe")
        if not ffprobe or not path.is_file():
            return False
        process = await asyncio.create_subprocess_exec(
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "json",
            str(path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await process.communicate()
        if process.returncode != 0:
            return False
        try:
            data = json.loads(stdout)
            return any(
                isinstance(stream, dict) and stream.get("codec_type") == "video"
                for stream in data.get("streams", [])
            )
        except (json.JSONDecodeError, AttributeError, TypeError):
            return False

    async def normalize(
        self,
        input_path: Path,
        output_path: Path,
        progress: Callable[[int], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> AudioInfo:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise AudioError("FFmpeg is not available; install FFmpeg and ensure it is on PATH")
        if not input_path.is_file():
            raise AudioError(f"Source audio is missing: {input_path}")
        if output_path.exists():
            raise AudioError(f"Refusing to overwrite existing normalized audio: {output_path}")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = output_path.with_name(f".{output_path.name}.{uuid4().hex}.tmp.wav")
        source_info = await self.probe(input_path)
        command = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(input_path),
            "-map",
            "0:a:0",
            "-ac",
            str(CHANNELS),
            "-ar",
            str(SAMPLE_RATE),
            "-c:a",
            "pcm_f32le",
            "-f",
            "wav",
            "-progress",
            "pipe:1",
            str(temporary),
        ]
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        progress_task = asyncio.create_task(
            self._read_progress(process.stdout, source_info.duration, progress)
        )
        stderr_task = asyncio.create_task(process.stderr.read())
        cancel_task = (
            asyncio.create_task(self._wait_for_cancellation(should_cancel))
            if should_cancel
            else None
        )
        try:
            if cancel_task is not None:
                done, _ = await asyncio.wait(
                    (progress_task, cancel_task), return_when=asyncio.FIRST_COMPLETED
                )
                if cancel_task in done:
                    process.terminate()
                    await asyncio.gather(progress_task, stderr_task, return_exceptions=True)
                    await process.wait()
                    raise CancellationRequested("Normalization cancelled")
            await progress_task
            stderr = await stderr_task
            return_code = await process.wait()
            if return_code != 0:
                message = stderr.decode(errors="replace").strip()
                raise AudioError(f"FFmpeg normalization failed: {message}")
            info = await self.probe(temporary)
            if info.sample_rate != SAMPLE_RATE or info.channels != CHANNELS:
                raise AudioError(
                    f"Normalized audio has unexpected format: {info.sample_rate} Hz, "
                    f"{info.channels} channels"
                )
            os.replace(temporary, output_path)
            if progress:
                progress(100)
            return info
        except asyncio.CancelledError:
            if process.returncode is None:
                process.kill()
                await process.wait()
            temporary.unlink(missing_ok=True)
            raise
        except CancellationRequested:
            temporary.unlink(missing_ok=True)
            raise
        except AudioError:
            temporary.unlink(missing_ok=True)
            raise
        except Exception as exc:
            if process.returncode is None:
                process.kill()
                await process.wait()
            temporary.unlink(missing_ok=True)
            raise AudioError(f"FFmpeg normalization failed: {exc}") from exc
        finally:
            tasks = [task for task in (progress_task, stderr_task, cancel_task) if task]
            for task in tasks:
                task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)

    @staticmethod
    async def _read_progress(
        stream: asyncio.StreamReader | None,
        duration: float,
        progress: Callable[[int], None] | None,
    ) -> None:
        if stream is None:
            return
        while line := await stream.readline():
            text = line.decode(errors="replace").strip()
            if not text.startswith("out_time_ms=") or not progress or duration <= 0:
                continue
            try:
                microseconds = int(text.split("=", 1)[1])
                progress(min(95, round(microseconds / 1_000_000 * 100 / duration)))
            except ValueError:
                continue

    @staticmethod
    async def _wait_for_cancellation(should_cancel: Callable[[], bool]) -> None:
        while not should_cancel():
            await asyncio.sleep(0.05)
