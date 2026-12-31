"""Match supplied lyric lines to recognized text while keeping their order."""

from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import groupby
import unicodedata


def normalized(text):
    return "".join(
        char for char in unicodedata.normalize("NFKD", text.casefold())
        if unicodedata.category(char)[0] in "LMN"
    )


def lyric_lines(text):
    return [line.strip() for line in text.splitlines() if normalized(line)]


@dataclass(frozen=True)
class MatchedWord:
    start_ms: int
    end_ms: int
    start_char: int
    end_char: int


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
        if not hits or len(hits) < len(line) * minimum_coverage:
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
        yield start, end, words


def match_line_times(lines, intervals, *, minimum_coverage=0.8):
    for match in match_lyric_lines(lines, intervals, minimum_coverage=minimum_coverage):
        yield match[:2] if match else None
