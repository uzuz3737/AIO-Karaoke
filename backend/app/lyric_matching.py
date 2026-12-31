"""Match supplied lyric lines to recognized text while keeping their order."""

from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from itertools import groupby
import unicodedata


def normalized(text):
    letters = []
    for char in unicodedata.normalize("NFKD", text.casefold()):
        category = unicodedata.category(char)[0]
        if category not in "LMN":
            continue
        # Transcribers often omit these marks. Keep the original marks in the
        # displayed ranges, while retaining vowel marks in scripts such as Thai and Devanagari.
        if category == "M" and unicodedata.name(char, "").startswith(("ARABIC ", "HEBREW ")):
            continue
        letters.append(char)
    return "".join(letters)


def lyric_lines(text):
    return [line.strip() for line in text.splitlines() if normalized(line)]


@dataclass(frozen=True)
class MatchedWord:
    start_ms: int
    end_ms: int
    start_char: int
    end_char: int


@dataclass(frozen=True)
class MatchedLine:
    start_ms: int
    end_ms: int
    words: list[MatchedWord]
    coverage: float

    def to_cue(self, text):
        return {
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "text": text,
            "words": [asdict(word) for word in self.words],
        }


def indexed_text(text):
    """Keep original character ranges, including combining marks, for display."""
    compact, positions = [], []
    start = 0
    while start < len(text):
        end = start + 1
        while end < len(text) and unicodedata.category(text[end]).startswith("M"):
            end += 1
        token = normalized(text[start:end])
        compact.append(token)
        positions.extend([(start, end)] * len(token))
        start = end
    return "".join(compact), positions


def match_lyric_lines(lines, intervals, *, minimum_coverage=0.8):
    observed = []
    word_indexes, intervals_by_index = [], []
    for start, end, word in intervals:
        token = normalized(word)
        if token and word != "<unk>" and end > start >= 0:
            observed.append(token)
            word_indexes.extend([len(intervals_by_index)] * len(token))
            intervals_by_index.append((start, end))
    expected = [indexed_text(line) for line in lines]
    blocks = SequenceMatcher(None, "".join(text for text, _ in expected), "".join(observed), autojunk=False)
    matches = {}
    for left, right, count in blocks.get_matching_blocks():
        matches.update((left + index, word_indexes[right + index]) for index in range(count))

    offset = 0
    for line, positions in expected:
        stop = offset + len(line)
        hits = [(matches[index], positions[index - offset]) for index in range(offset, stop) if index in matches]
        offset = stop
        coverage = len(hits) / len(line) if line else 0
        if not hits or coverage < minimum_coverage:
            yield None
            continue
        start = intervals_by_index[hits[0][0]][0]
        end = intervals_by_index[hits[-1][0]][1]
        if end <= start:
            yield None
            continue
        words = []
        previous_end = 0
        previous_time = start
        for index, group in groupby(hits, key=lambda hit: hit[0]):
            ranges = [position for _, position in group]
            first, last = max(previous_end, ranges[0][0]), ranges[-1][1]
            word_start, word_end = intervals_by_index[index]
            if last > first and word_start >= previous_time and word_end <= end:
                words.append(MatchedWord(word_start, word_end, first, last))
                previous_end, previous_time = last, word_start
        yield MatchedLine(start, end, words, coverage)
