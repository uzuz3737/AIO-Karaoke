"""Find lyric sections in a vocal stem with local multilingual Whisper."""

from collections import Counter
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys
import unicodedata
import wave

from ..lyric_matching import lyric_lines, match_lyric_lines
from .asr_runner import SAMPLE_RATE, load_model, read_vocals, word_intervals

PADDING_MS = 650
SCRIPT_LANGUAGES = {
    "THAI": "th", "HANGUL": "ko", "HIRAGANA": "ja", "KATAKANA": "ja",
    "GREEK": "el", "GEORGIAN": "ka", "ARMENIAN": "hy", "TAMIL": "ta",
}


@dataclass
class Section:
    language: str | None
    start_ms: int
    end_ms: int
    line_indexes: list[int]


def section_language(line, detect):
    scripts = Counter(
        unicodedata.name(char, "").partition(" ")[0] for char in line if char.isalpha()
    )
    if not scripts:
        return None
    script, count = scripts.most_common(1)[0]
    if count >= sum(scripts.values()) * 0.65 and script in SCRIPT_LANGUAGES:
        return SCRIPT_LANGUAGES[script]
    japanese = sum(scripts[name] for name in ("CJK", "HIRAGANA", "KATAKANA"))
    if japanese == sum(scripts.values()) and scripts["HIRAGANA"] + scripts["KATAKANA"]:
        return "ja"

    language, probability, _ = detect()
    return language if probability >= 0.4 else None


def recover_missing_matches(lines, matches, duration_ms, recognize):
    index = 0
    while index < len(matches):
        if matches[index] is not None:
            index += 1
            continue
        first = index
        while index < len(matches) and matches[index] is None:
            index += 1
        start = matches[first - 1].end_ms if first else 0
        end = matches[index].start_ms if index < len(matches) else duration_ms
        if end - start >= 350:
            matches[first:index] = match_lyric_lines(
                lines[first:index], recognize(start, end), minimum_coverage=0.65,
            )


def plan_sections(lines, intervals, duration_ms, detect, recover=None):
    sections = []
    previous_end = 0
    matches = list(match_lyric_lines(lines, intervals, minimum_coverage=0.65))
    if recover:
        recover_missing_matches(lines, matches, duration_ms, recover)
    for index, (line, match) in enumerate(zip(lines, matches)):
        if match is None:
            continue
        start, end = max(previous_end, match.start_ms), min(duration_ms, match.end_ms)
        if end <= start:
            continue
        language = section_language(line, lambda: detect(start, end)) if detect else None
        previous_end = end
        last = sections[-1] if sections else None
        if (
            last and last.language == language and last.line_indexes[-1] == index - 1
            and start - last.end_ms <= 4000 and end - last.start_ms <= 30000
        ):
            last.end_ms = end
            last.line_indexes.append(index)
        else:
            sections.append(Section(language, start, end, [index]))

    # Leave room for timing errors in the draft without crossing the adjacent section.
    boundaries = [(section.start_ms, section.end_ms) for section in sections]
    for index, section in enumerate(sections):
        earlier = boundaries[index - 1][1] if index else 0
        later = boundaries[index + 1][0] if index + 1 < len(sections) else duration_ms
        section.start_ms -= min(PADDING_MS, (section.start_ms - earlier) // 2)
        section.end_ms += min(PADDING_MS, (later - section.end_ms) // 2)
    return sections, [
        match.to_cue(line) if match and match.coverage >= .8 and match.words else None
        for line, match in zip(lines, matches)
    ]


def detect_section_language(model, audio):
    # CTranslate2 accepts a shorter encoder input. Skip the usual 30 seconds
    # of padding on confident short sections and retry uncertain ones normally.
    audio = audio[:model.feature_extractor.n_samples]
    if len(audio) >= SAMPLE_RATE:
        features = model.feature_extractor(audio)
        frame_count = features.shape[-1] // 2 * 2
        language, probability = model.model.detect_language(model.encode(features[..., :frame_count]))[0][0]
        if probability >= .7:
            return language[2:-2], probability, None
    return model.detect_language(audio=audio)


def write_model_audio(path, audio):
    import numpy as np

    samples = np.clip(audio * 32768, -32768, 32767).astype("<i2")
    with wave.open(path, "wb") as output:
        output.setparams((1, 2, SAMPLE_RATE, 0, "NONE", ""))
        output.writeframes(samples.tobytes())


def main(source, reference, output, cache, model_audio=None):
    lines = lyric_lines(Path(reference).read_text(encoding="utf-8"))
    model = load_model("small", cache)
    audio = read_vocals(source)
    duration_ms = round(len(audio) * 1000 / SAMPLE_RATE)
    samples_per_ms = SAMPLE_RATE // 1000
    print(5, flush=True)

    def recognize(start, end, window, report_progress=False):
        samples = audio[start * samples_per_ms:end * samples_per_ms]
        segments, info = model.transcribe(
            samples, multilingual=True, word_timestamps=True, condition_on_previous_text=False,
            vad_filter=False, beam_size=3, chunk_length=window,
        )
        last_progress = 5
        for segment in segments:
            if report_progress and info.duration:
                progress = min(82, round(80 * segment.end / info.duration))
                if progress > last_progress:
                    print(progress, flush=True)
                    last_progress = progress
            yield from word_intervals(segment, start)

    def detect(start, end):
        # Use the line's own audio so different languages can share the same script.
        return detect_section_language(model, audio[start * samples_per_ms:end * samples_per_ms])

    sections, estimates = plan_sections(
        lines, recognize(0, duration_ms, 15, report_progress=True), duration_ms, detect if model_audio else None,
        recover=lambda start, end: recognize(start, end, 8),
    )
    if model_audio:
        write_model_audio(model_audio, audio)
    result = {"sections": [asdict(section) for section in sections], "estimates": estimates}
    Path(output).write_text(json.dumps(result), encoding="utf-8")
    print(95, flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
