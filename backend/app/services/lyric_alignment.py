"""Map word alignments back to the user's original lyric lines."""

from dataclasses import asdict

from ..lyric_matching import lyric_lines, match_lyric_lines
from .errors import PipelineError
from .lyrics import Cue, LyricsTrack


def aligned_lines(lines, alignment):
    tiers = alignment.get("tiers", {})
    if isinstance(tiers, dict):
        intervals = tiers.get("words", {}).get("entries", [])
    else:
        intervals = next((tier["entries"] for tier in tiers if tier.get("name") == "words"), [])
    matches = match_lyric_lines(
        lines, ((round(start * 1000), round(end * 1000), word) for start, end, word in intervals),
    )
    return [
        Cue(start_ms=match[0], end_ms=match[1], text=line, words=[asdict(word) for word in match[2]])
        if match else None
        for line, match in zip(lines, matches)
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
