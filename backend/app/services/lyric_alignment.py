"""Map word alignments back to the user's original lyric lines."""

from ..lyric_matching import lyric_lines, match_line_times
from .errors import PipelineError
from .lyrics import Cue, LyricsTrack


def aligned_lines(lines, alignment):
    tiers = alignment.get("tiers", {})
    if isinstance(tiers, dict):
        intervals = tiers.get("words", {}).get("entries", [])
    else:
        intervals = next((tier["entries"] for tier in tiers if tier.get("name") == "words"), [])
    times = match_line_times(
        lines, ((round(start * 1000), round(end * 1000), word) for start, end, word in intervals),
    )
    return [
        Cue(start_ms=span[0], end_ms=span[1], text=line) if span else None
        for line, span in zip(lines, times)
    ]


def aligned_track(text, alignment, language, model):
    lines = lyric_lines(text)
    cues, unmatched = [], []
    for line, cue in zip(lines, aligned_lines(lines, alignment)):
        if cue is None:
            unmatched.append(line)
        else:
            cues.append(cue)
    if not cues:
        raise PipelineError("The local aligner could not match any lyric lines. Check the recording and lyric text.")
    return LyricsTrack(provider="mfa", language=language, cues=cues, unmatched_lines=unmatched, alignment_model=model)
