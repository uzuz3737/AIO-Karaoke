"""Map word alignments back to the user's original lyric lines."""

from ..lyric_matching import lyric_lines, match_lyric_lines
from .errors import PipelineError
from .lyrics import Cue, LyricsTrack


def aligned_lines(lines, alignment, *, clip=None):
    tiers = alignment.get("tiers", {})
    if isinstance(tiers, dict):
        intervals = tiers.get("words", {}).get("entries", [])
    else:
        intervals = next((tier["entries"] for tier in tiers if tier.get("name") == "words"), [])
    words = ((round(start * 1000), round(end * 1000), label) for start, end, label in intervals
             if label not in {"", "<eps>", "<sil>"})
    if clip:
        start_ms, end_ms = clip
        words = ((max(start, start_ms), min(end, end_ms), label) for start, end, label in words
                 if start_ms <= (start + end) / 2 < end_ms)
    matches = match_lyric_lines(lines, words)
    return [
        Cue(**match.to_cue(line)) if match else None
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
