"""Find lyric sections in a vocal stem with local multilingual Whisper."""

from collections import Counter
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import subprocess
import sys
import unicodedata

from ..lyric_matching import lyric_lines, match_line_times
from .asr_runner import load_model

SAMPLE_RATE = 16000
PADDING_MS = 650
SCRIPT_LANGUAGES = {
    "THAI": "th", "HANGUL": "ko", "HIRAGANA": "ja", "KATAKANA": "ja",
    "GREEK": "el", "GEORGIAN": "ka", "ARMENIAN": "hy", "TAMIL": "ta",
}
LATIN_LANGUAGES = set("az bs ca cs cy da de en es et eu fi fr gl hr hu id is it la lt lv ms mt nl no pl pt ro sk sl sq sv sw tl tr uz vi".split())


@dataclass
class Section:
    language: str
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

    language, probability, candidates = detect()
    if script == "LATIN":
        # A short English line can sit inside a longer window dominated by another language.
        return next((code for code, score in candidates if code in LATIN_LANGUAGES and score >= 0.25), None)
    return language if probability >= 0.4 else None


def recover_missing_spans(lines, spans, duration_ms, recognize):
    index = 0
    while index < len(spans):
        if spans[index] is not None:
            index += 1
            continue
        first = index
        while index < len(spans) and spans[index] is None:
            index += 1
        start = spans[first - 1][1] if first else 0
        end = spans[index][0] if index < len(spans) else duration_ms
        if end - start >= 350:
            spans[first:index] = match_line_times(
                lines[first:index], recognize(start, end), minimum_coverage=0.65,
            )


def plan_sections(lines, intervals, duration_ms, detect, recover=None):
    sections = []
    previous_end = 0
    spans = list(match_line_times(lines, intervals, minimum_coverage=0.65))
    if recover:
        recover_missing_spans(lines, spans, duration_ms, recover)
    for index, (line, span) in enumerate(zip(lines, spans)):
        if span is None:
            continue
        start, end = max(previous_end, span[0]), min(duration_ms, span[1])
        if end <= start:
            continue
        language = section_language(line, lambda: detect(start, end))
        previous_end = end
        if not language:
            continue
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
    return sections


def main(source, reference, output, cache):
    import numpy as np

    lines = lyric_lines(Path(reference).read_text(encoding="utf-8"))
    model = load_model("small", cache)
    # Read the stem as mono PCM, independent of the ASR environment's PyAV build.
    decoded = subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", source,
         "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"],
        stdin=subprocess.DEVNULL, capture_output=True, check=False,
    )
    if decoded.returncode or not decoded.stdout:
        raise SystemExit("Could not read the vocal stem. " + decoded.stderr.decode(errors="replace").strip())
    audio = np.frombuffer(decoded.stdout, dtype="<f4")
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
            for word in segment.words or ():
                if math.isfinite(word.start) and math.isfinite(word.end) and word.end > word.start:
                    yield start + round(word.start * 1000), start + round(word.end * 1000), word.word

    def detect(start, end):
        # Use the line's own audio so different languages can share the same script.
        return model.detect_language(audio=audio[start * samples_per_ms:end * samples_per_ms])

    sections = plan_sections(
        lines, recognize(0, duration_ms, 15, report_progress=True), duration_ms, detect,
        recover=lambda start, end: recognize(start, end, 8),
    )
    Path(output).write_text(json.dumps([asdict(section) for section in sections]), encoding="utf-8")
    print(95, flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
