"""Map word alignments back to the user's original lyric lines."""

from difflib import SequenceMatcher
import unicodedata

from .errors import PipelineError
from .lyrics import Cue, LyricsTrack

MAX_REFERENCE = 20_000


def _normalized(text):
    return "".join(
        char for char in unicodedata.normalize("NFKC", text.casefold())
        if unicodedata.category(char)[0] in "LMN"
    )


def aligned_track(text, alignment, language, model):
    tiers = alignment.get("tiers", {})
    if isinstance(tiers, dict):
        intervals = tiers.get("words", {}).get("entries", [])
    else:
        intervals = next((tier["entries"] for tier in tiers if tier.get("name") == "words"), [])
    observed = []
    word_times = []
    for start, end, word in intervals:
        token = _normalized(word)
        if token and word != "<unk>":
            observed.append(token)
            word_times.extend([(round(start * 1000), round(end * 1000))] * len(token))
    lines = [line.strip() for line in text.splitlines() if _normalized(line)]
    normalized = [_normalized(line) for line in lines]
    matches = {}
    for left, right, count in SequenceMatcher(None, "".join(normalized), "".join(observed), autojunk=False).get_matching_blocks():
        matches.update((left + index, word_times[right + index]) for index in range(count))

    cues, unmatched = [], []
    offset = 0
    for line, compact in zip(lines, normalized):
        times = [matches[index] for index in range(offset, offset + len(compact)) if index in matches]
        offset += len(compact)
        if len(times) < len(compact) * .8 or times[-1][1] <= times[0][0]:
            unmatched.append(line)
        else:
            cues.append(Cue(start_ms=times[0][0], end_ms=times[-1][1], text=line))
    if not cues:
        raise PipelineError("The local aligner could not match any lyric lines. Check the recording and lyric text.")
    return LyricsTrack(provider="mfa", language=language, cues=cues, unmatched_lines=unmatched, alignment_model=model)
