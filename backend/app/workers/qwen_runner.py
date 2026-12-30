"""Transcribe short vocal phrases with the optional Qwen singing model."""

import json
import os
from pathlib import Path
import sys

LANGUAGES = dict(zip(
    "zh en yue ar de fr es pt id it ko ru th vi ja tr hi ms nl sv da fi pl cs fil fa el hu mk ro".split(),
    "Chinese English Cantonese Arabic German French Spanish Portuguese Indonesian Italian Korean Russian Thai Vietnamese Japanese Turkish Hindi Malay Dutch Swedish Danish Finnish Polish Czech Filipino Persian Greek Hungarian Macedonian Romanian".split(),
))


def phrases(audio, rate):
    import numpy as np

    start = 0
    while start < len(audio):
        stop = min(len(audio), start + 14 * rate)
        if stop < len(audio):
            # Break near a trough instead of cutting each phrase at a fixed time.
            candidates = range(start + 9 * rate, stop, rate // 4)
            stop = min(candidates, key=lambda sample: float(np.mean(np.abs(audio[sample:sample + rate // 8]))))
        chunk = audio[start:stop]
        if float(np.mean(np.abs(chunk))) > 0.0003:
            yield start, stop, chunk
        start = stop


def main(source, output, cache, language):
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HOME"] = cache
    import librosa
    import torch
    from qwen_asr import Qwen3ASRModel

    language_name = LANGUAGES.get(language) if language else None
    if language and not language_name:
        raise ValueError("This language code is unavailable for Qwen. Use Auto detect.")
    cuda = torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    model = Qwen3ASRModel.from_pretrained(
        "Qwen/Qwen3-ASR-1.7B",
        dtype=torch.bfloat16 if cuda else torch.float32,
        device_map="cuda:0" if cuda else "cpu",
        max_inference_batch_size=1, max_new_tokens=256,
    )
    audio, rate = librosa.load(source, sr=16000, mono=True)
    cues = []
    detected = language
    for start, end, samples in phrases(audio, rate):
        result = model.transcribe(audio=(samples, rate), language=language_name)[0]
        words = " ".join(result.text.split())
        if words:
            cues.append({"start_ms": round(start * 1000 / rate), "end_ms": round(end * 1000 / rate),
                         "text": words[:2000]})
            detected = detected or result.language
        print(round(5 + 90 * end / len(audio)), flush=True)
    Path(output).write_text(json.dumps({"language": detected or None, "cues": cues}), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
