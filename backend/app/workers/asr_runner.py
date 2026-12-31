"""Run faster-whisper on a prepared vocal stem in a cancellable child process."""

import json
import math
import os
import sys
from pathlib import Path


def load_model(size, cache):
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    from faster_whisper import WhisperModel

    return WhisperModel(
        size, device="cpu", compute_type="int8",
        cpu_threads=min(4, os.cpu_count() or 1), download_root=cache,
    )


def main(source: str, output: str, cache: str, language: str, size: str = "small") -> None:
    model = load_model(size, cache)
    print(5, flush=True)
    # Use Whisper's own no-speech detection. The optional Silero VAD would
    # initialize a separate ONNX runtime, which this subprocess does not need.
    segments, info = model.transcribe(
        source, language=language or None, vad_filter=False,
        condition_on_previous_text=False, beam_size=3,
    )
    cues = []
    last_progress = 5
    for segment in segments:
        if not math.isfinite(segment.start) or not math.isfinite(segment.end):
            continue
        text = " ".join(segment.text.split())
        start = max(0, round(segment.start * 1000))
        end = round(segment.end * 1000)
        if text and end > start:
            cues.append(dict(start_ms=start, end_ms=end, text=text[:2000]))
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
