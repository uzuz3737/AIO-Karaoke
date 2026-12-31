import asyncio
import json
from importlib.util import find_spec
import os
import signal
import sys
import tempfile
from pathlib import Path

from ..lyric_matching import lyric_lines
from .alignment_models import AUTO_ALIGNMENT_MODEL, AUTO_PRESETS, FAST_ALIGNMENT_MODEL, PRESETS, ensure_model
from .errors import CancellationRequested, PipelineError
from .lyric_alignment import aligned_lines, aligned_track
from .lyrics import MAX_CUES, Cue, LyricsTrack
from .storage import ROOT_DIR
from .whisper_cuda import whisper_environment

ASR_NAME = "faster-whisper small"


class WhisperGpuError(PipelineError):
    """The Whisper worker failed before it could complete GPU inference."""


def retry_whisper_on_cpu(device, code, error):
    if device in {"cuda", "mps"}:
        return True
    if device == "cpu":
        return False
    return code < 0 or code >= 0xc0000000 or any(
        name in error.lower() for name in ("cuda", "cudnn", "cublas", "nvrtc", "metal", "mps")
    )


def managed_asr_python() -> Path:
    name = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    return ROOT_DIR / "engines/asr/.venv" / name


def asr_interpreter() -> str | None:
    python = managed_asr_python()
    if python.is_file() and (python.parents[1] / ".ready").is_file():
        return str(python)
    return sys.executable if find_spec("faster_whisper") is not None else None


def qwen_interpreter() -> str | None:
    suffix = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    folder = ROOT_DIR / "engines/qwen/.venv"
    python = folder / suffix
    return str(python) if python.is_file() and (folder / ".ready").is_file() else None


def mfa_command() -> list[str] | None:
    folder = ROOT_DIR / "engines/mfa"
    executable = folder / ("micromamba.exe" if os.name == "nt" else "micromamba")
    if executable.is_file() and (folder / ".ready").is_file() and (folder / "environment/conda-meta/history").is_file():
        return [str(executable), "--root-prefix", str(ROOT_DIR / "runtime/cache/mamba"),
                "run", "--prefix", str(folder / "environment"), "python"]
    return None


def asr_cache() -> Path:
    cache = Path(os.getenv("KARAOKE_ASR_MODELS_DIR", ROOT_DIR / "models/asr")).resolve()
    cache.mkdir(parents=True, exist_ok=True)
    return cache


class Transcriber:
    def __init__(self) -> None:
        self.process: asyncio.subprocess.Process | None = None

    async def cancel(self) -> None:
        process = self.process
        if process is None or process.returncode is not None:
            return
        try:
            if os.name == "nt":
                process.terminate()
            else:
                os.killpg(process.pid, signal.SIGTERM)
            await asyncio.wait_for(process.wait(), 5)
        except TimeoutError:
            try:
                if os.name == "nt":
                    process.kill()
                else:
                    os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await process.wait()
        except ProcessLookupError:
            pass

    async def run(
        self, source: Path, language, progress, should_cancel, *, engine="whisper", text=None,
        alignment_model=None,
    ) -> LyricsTrack:
        fast = engine == "mfa" and alignment_model == FAST_ALIGNMENT_MODEL
        aligner = mfa_command() if engine == "mfa" and not fast else None
        if engine == "mfa" and not fast and not aligner:
            raise PipelineError("Install local lyric alignment in Settings → Components.")
        env = {**os.environ}
        env.pop("KARAOKE_AUDIOSHAKE_API_KEY", None)
        env.pop("KARAOKE_MUSIXMATCH_API_KEY", None)
        if aligner:
            env.update(
                MFA_ROOT_DIR=str(ROOT_DIR / "models/mfa"), PYTHONUTF8="1",
                PYTHONIOENCODING="utf-8", NO_COLOR="1",
            )
        try:
            async with asyncio.timeout(1800):
                with tempfile.TemporaryDirectory(prefix="karaoke-asr-") as temp:
                    folder = Path(temp)
                    if engine == "mfa":
                        if alignment_model in {AUTO_ALIGNMENT_MODEL, FAST_ALIGNMENT_MODEL}:
                            return await self._align_mixed(
                                aligner, source, folder, text, env, progress, should_cancel, fast=fast,
                            )
                        # Older jobs stored a language without an explicit model. Early jobs defaulted to Thai.
                        key = alignment_model or AUTO_PRESETS.get(language or "th")
                        if key not in PRESETS:
                            raise PipelineError("The selected local alignment model is unavailable.")
                        progress(3, "preparing_alignment_model")
                        assets = await ensure_model(key, ROOT_DIR / "models/mfa", should_cancel)
                        progress(8, "aligning_lyrics")
                        data = await self._align(aligner, source, folder, text, key, assets, env, should_cancel)
                        return aligned_track(text, data, PRESETS[key].language, key)
                    return await self._transcribe(source, folder, language, engine, env, progress, should_cancel)
        except TimeoutError as exc:
            task = "Lyric alignment" if engine == "mfa" else "ASR"
            raise PipelineError(f"{task} did not finish within 30 minutes.") from exc

    async def _transcribe(self, source, folder, language, engine, env, progress, should_cancel):
        python = qwen_interpreter() if engine == "qwen" else asr_interpreter()
        if not python:
            raise PipelineError("Install the transcription engine in Settings → Components.")
        output = folder / "subtitles.json"
        worker = "qwen_runner" if engine == "qwen" else "asr_runner"
        args = [python, "-m", f"app.workers.{worker}", str(source), str(output),
                str(asr_cache()), language or ""]
        if engine == "whisper-large":
            args.append("large-v3")
        if engine == "qwen":
            data = await self._run_worker(
                args, output, env, should_cancel, progress=progress, cwd=ROOT_DIR / "backend",
            )
        else:
            data = await self._run_whisper_worker(args, output, env, progress, should_cancel)
        if not data.get("cues"):
            raise PipelineError("No intelligible lyrics were detected in the vocal stem.")
        return LyricsTrack(provider="qwen" if engine == "qwen" else "faster-whisper", **data)

    async def _align(self, aligner, source, folder, text, key, assets, env, should_cancel, clip=()):
        acoustic, dictionary = assets
        transcript, output = folder / "lyrics.lab", folder / "subtitles.json"
        transcript.write_text(text, encoding="utf-8")
        args = [
            *aligner, str(ROOT_DIR / "backend/app/workers/mfa_runner.py"), str(source),
            str(transcript), str(output), PRESETS[key].language, str(acoustic), str(dictionary),
            *map(str, clip),
        ]
        return await self._run_worker(
            args, output, env, should_cancel, task=f"Lyric alignment failed ({PRESETS[key].label})",
        )

    async def _align_batch(self, aligner, vocal, folder, sections, lines, key, assets, env, should_cancel):
        acoustic, dictionary = assets
        output = folder / "aligned.json"
        manifest = folder / "sections.json"
        manifest.write_text(json.dumps([
            {"start_ms": section["start_ms"], "end_ms": section["end_ms"],
             "text": "\n".join(lines[index] for index in section["line_indexes"])}
            for section in sections
        ]), encoding="utf-8")
        args = [
            *aligner, str(ROOT_DIR / "backend/app/workers/mfa_runner.py"), "--batch",
            str(vocal), str(manifest), str(output), PRESETS[key].language, str(acoustic), str(dictionary),
        ]
        return await self._run_worker(
            args, output, env, should_cancel, task=f"Lyric alignment failed ({PRESETS[key].label})",
        )

    async def _align_mixed(self, aligner, source, folder, text, env, progress, should_cancel, *, fast):
        python = asr_interpreter()
        if not python:
            raise PipelineError("Install Lyric transcription in Settings → Components for mixed-language alignment.")
        lines = lyric_lines(text)
        if not lines or len(lines) > MAX_CUES:
            raise PipelineError(f"Supply between 1 and {MAX_CUES} lyric lines.")
        reference, output, vocal = folder / "reference.txt", folder / "sections.json", folder / "vocals-16k.wav"
        reference.write_text(text, encoding="utf-8")
        progress(5, "detecting_lyric_sections")
        args = [python, "-m", "app.workers.mixed_alignment_runner", str(source),
                str(reference), str(output), str(asr_cache())]
        if not fast:
            args.append(str(vocal))
        plan = await self._run_whisper_worker(args, output, env, progress, should_cancel, mixed=True)
        sections = plan["sections"]
        if not sections:
            raise PipelineError(
                "Could not locate the supplied lyric sections in the recording. "
                "Check that the lyrics match the recording and put each language on its own line."
            )
        cues = {}
        used = []
        languages = set()
        estimated = 0
        first_error = None
        batches = {}
        processed = 0
        if fast:
            progress(95, "estimating_lyric_timing")
        for section in sections:
            language = section["language"]
            key = AUTO_PRESETS.get(language)
            if not fast and key is not None:
                batches.setdefault(key, []).append(section)
                continue
            processed += 1
            for line in section["line_indexes"]:
                if estimate := plan["estimates"][line]:
                    cues[line] = Cue.model_validate(estimate)
                    languages.add(language)
                    estimated += 1
        for key, batch in batches.items():
            if should_cancel():
                raise CancellationRequested("Alignment cancelled")
            start_progress = 45 + round(processed / len(sections) * 49)
            preset = PRESETS[key]
            progress(start_progress, f"preparing_alignment_model ({preset.label})")
            assets = await ensure_model(key, ROOT_DIR / "models/mfa", should_cancel)
            section_count = f"{len(batch)} sections" if len(batch) > 1 else "1 section"
            progress(start_progress, f"aligning_lyrics ({section_count}, {preset.label})")
            batch_folder = folder / key
            batch_folder.mkdir()
            try:
                data = await self._align_batch(aligner, vocal, batch_folder, batch, lines, key, assets, env, should_cancel)
            except CancellationRequested:
                raise
            except PipelineError as exc:
                # One difficult section can stop an MFA batch. Retry independently
                # so it cannot prevent other sections from being aligned.
                results, error = await self._align_separately(
                    aligner, vocal, batch_folder, batch, lines, key, assets, env, should_cancel,
                    lambda index: progress(
                        45 + round((processed + index) / len(sections) * 49),
                        f"retrying_lyric_section ({index + 1}/{len(batch)}, {preset.label})",
                    ),
                )
                first_error = first_error or error or exc
            else:
                results = {}
                for section in batch:
                    indexes = section["line_indexes"]
                    section_lines = [lines[index] for index in indexes]
                    clip = (section["start_ms"], section["end_ms"])
                    results.update(
                        (index, cue) for index, cue in zip(indexes, aligned_lines(section_lines, data, clip=clip))
                        if cue
                    )
            if results:
                cues.update(results)
                languages.add(preset.language)
                used.append(key)
            processed += len(batch)
        if not cues:
            raise first_error or PipelineError("The selected models could not align any lyric lines to the detected sections.")
        return LyricsTrack(
            provider="mfa", language=next(iter(languages)) if len(languages) == 1 else "mul",
            alignment_model=FAST_ALIGNMENT_MODEL if fast else AUTO_ALIGNMENT_MODEL, alignment_models_used=used,
            estimated_cue_count=estimated,
            whisper_device=plan.get("whisper_device"),
            cues=[cues[index] for index in sorted(cues)],
            unmatched_lines=[line for index, line in enumerate(lines) if index not in cues],
        )

    async def _align_separately(self, aligner, vocal, folder, sections, lines, key, assets, env, should_cancel, progress):
        cues = {}
        first_error = None
        for index, section in enumerate(sections):
            progress(index)
            clip_folder = folder / f"section-{index + 1}"
            clip_folder.mkdir()
            indexes = section["line_indexes"]
            section_lines = [lines[line] for line in indexes]
            start, end = section["start_ms"], section["end_ms"]
            try:
                data = await self._align(
                    aligner, vocal, clip_folder, "\n".join(section_lines), key, assets, env,
                    should_cancel, clip=(start, end),
                )
            except CancellationRequested:
                raise
            except PipelineError as exc:
                first_error = first_error or exc
                continue
            for line, cue in zip(indexes, aligned_lines(section_lines, data)):
                if cue and (shifted := cue.shifted(start, limit_ms=end)):
                    cues[line] = shifted
        return cues, first_error

    async def _run_whisper_worker(self, args, output, env, progress, should_cancel, *, mixed=False):
        reached = 5
        device = None
        stage = "detecting_lyric_sections" if mixed else "transcribing_lyrics"

        def report(value):
            nonlocal reached
            reached = max(reached, 5 + round(value * .4) if mixed else value)
            label = {"cuda": "GPU", "mps": "Apple GPU", "cpu": "CPU"}.get(device)
            progress(reached, f"{stage} ({label})" if label else stage)

        def select_device(selected):
            nonlocal device
            device = selected
            report(5)

        async def execute(settings):
            return await self._run_worker(
                args, output, settings, should_cancel, cwd=ROOT_DIR / "backend",
                progress=report, on_device=select_device,
                task="Could not detect lyric sections" if mixed else None,
            )

        try:
            data = await execute(whisper_environment(ROOT_DIR, args[0], env))
        except WhisperGpuError:
            progress(reached, "retrying_whisper_on_cpu")
            device = None
            output.unlink(missing_ok=True)
            data = await execute({**env, "KARAOKE_WHISPER_DEVICE": "cpu"})
        if device:
            data["whisper_device"] = device
        return data

    async def _run_worker(self, args, output, env, should_cancel, *, progress=None, task=None, cwd=None, on_device=None):
        if should_cancel():
            raise CancellationRequested("Transcription cancelled")
        device = None
        with tempfile.TemporaryFile() as log:
            try:
                self.process = await asyncio.create_subprocess_exec(
                    *args, env=env, cwd=cwd, start_new_session=os.name != "nt",
                    stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=log,
                )
                assert self.process.stdout is not None
                async for line in self.process.stdout:
                    if should_cancel():
                        raise CancellationRequested("Transcription cancelled")
                    value = line.strip()
                    if on_device and value in {b"whisper-device:cpu", b"whisper-device:cuda", b"whisper-device:mps"}:
                        device = value.partition(b":")[2].decode("ascii")
                        on_device(device)
                    if progress and value.isdigit():
                        progress(min(95, max(5, int(value))))
                code = await self.process.wait()
                if should_cancel():
                    raise CancellationRequested("Transcription cancelled")
                if code:
                    end = log.seek(0, os.SEEK_END)
                    log.seek(max(0, end - 4096))
                    error = log.read().decode(errors="replace").strip()
                    failure = PipelineError
                    if (
                        on_device and env.get("KARAOKE_WHISPER_DEVICE", "").lower() != "cpu"
                        and retry_whisper_on_cpu(device, code, error)
                    ):
                        failure = WhisperGpuError
                    if task:
                        raise failure(f"{task}. {error or f'Worker exited with code {code}.'}")
                    last_line = error.splitlines()[-1] if error else "Check the model cache and ASR installation."
                    raise failure(f"ASR failed. {last_line}")
                return json.loads(output.read_text(encoding="utf-8"))
            finally:
                await self.cancel()
                self.process = None
