"""Run faster-whisper on a prepared vocal stem in a cancellable child process."""

import json
import math
import os
import platform
import subprocess
import sys
from pathlib import Path

from ..lyric_matching import match_lyric_lines

SAMPLE_RATE = 16000
_dll_handles = []


def whisper_device(ctranslate2):
    if os.getenv("KARAOKE_WHISPER_DEVICE", "").lower() == "cpu":
        return "cpu"
    try:
        if sys.platform in {"linux", "win32"} and ctranslate2.get_cuda_device_count() > 0:
            return "cuda"
        if sys.platform == "darwin" and platform.machine().lower() in {"arm64", "aarch64"}:
            if ctranslate2.get_supported_compute_types("mps"):
                return "mps"
    except (OSError, RuntimeError, ValueError):
        pass
    return "cpu"


def load_model(size, cache):
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    if sys.platform == "win32" and os.getenv("KARAOKE_WHISPER_DEVICE", "").lower() != "cpu":
        for path in filter(None, os.getenv("KARAOKE_CUDA_LIBRARY_DIRS", "").split(os.pathsep)):
            try:
                _dll_handles.append(os.add_dll_directory(path))
            except OSError:
                continue

    import ctranslate2
    from faster_whisper import WhisperModel

    device = whisper_device(ctranslate2)
    print(f"whisper-device:{device}", flush=True)
    compute_type = "float16" if device == "mps" else "int8"
    if device == "cuda":
        supported = ctranslate2.get_supported_compute_types("cuda")
        compute_type = next(
            (choice for choice in ("int8_float16", "float16", "int8_float32") if choice in supported),
            "auto",
        )
    return WhisperModel(
        size, device=device, compute_type=compute_type,
        cpu_threads=min(4, os.cpu_count() or 1), download_root=cache,
    )


def read_vocals(source):
    import numpy as np

    # Read mono PCM without relying on the ASR environment's PyAV build.
    decoded = subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", source,
         "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"],
        stdin=subprocess.DEVNULL, capture_output=True, check=False,
    )
    if decoded.returncode or not decoded.stdout:
        raise SystemExit("Could not read the vocal stem. " + decoded.stderr.decode(errors="replace").strip())
    return np.frombuffer(decoded.stdout, dtype="<f4")


def word_intervals(segment, offset_ms=0):
    for word in segment.words or ():
        if math.isfinite(word.start) and math.isfinite(word.end) and word.end > word.start:
            yield offset_ms + round(word.start * 1000), offset_ms + round(word.end * 1000), word.word


def main(source: str, output: str, cache: str, language: str, size: str = "small") -> None:
    audio = read_vocals(source)
    model = load_model(size, cache)
    print(5, flush=True)
    # Use Whisper's own no-speech detection. The optional Silero VAD would
    # initialize a separate ONNX runtime, which this subprocess does not need.
    segments, info = model.transcribe(
        audio, language=language or None, multilingual=not language, vad_filter=False,
        condition_on_previous_text=False, beam_size=3, word_timestamps=True,
    )
    cues = []
    last_progress = 5
    for segment in segments:
        if not math.isfinite(segment.start) or not math.isfinite(segment.end):
            continue
        text = " ".join(segment.text.split())[:2000]
        start = max(0, round(segment.start * 1000))
        end = round(segment.end * 1000)
        if text and end > start:
            intervals = ((max(start, a), min(end, b), word) for a, b, word in word_intervals(segment))
            match = next(match_lyric_lines([text], intervals))
            cue = dict(start_ms=start, end_ms=end, text=text)
            if match and match.words:
                cue["words"] = match.to_cue(text)["words"]
            cues.append(cue)
        if len(cues) > 3000:
            raise ValueError("This recording returned too many subtitle segments.")
        if info.duration > 0:
            progress = min(95, max(last_progress, round(segment.end / info.duration * 95)))
            if progress > last_progress:
                last_progress = progress
                print(progress, flush=True)
    Path(output).write_text(json.dumps({"language": info.language, "cues": cues}), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
