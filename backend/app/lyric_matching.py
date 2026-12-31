"""Match supplied lyric lines to recognized text while keeping their order."""

from difflib import SequenceMatcher
import unicodedata


def normalized(text):
    return "".join(
        char for char in unicodedata.normalize("NFKC", text.casefold())
        if unicodedata.category(char)[0] in "LMN"
    )


def lyric_lines(text):
    return [line.strip() for line in text.splitlines() if normalized(line)]


def match_line_times(lines, intervals, *, minimum_coverage=0.8):
    observed = []
    word_times = []
    for start, end, word in intervals:
        token = normalized(word)
        if token and word != "<unk>":
            observed.append(token)
            word_times.extend([(start, end)] * len(token))
    expected = [normalized(line) for line in lines]
    blocks = SequenceMatcher(None, "".join(expected), "".join(observed), autojunk=False)
    matches = {}
    for left, right, count in blocks.get_matching_blocks():
        matches.update((left + index, word_times[right + index]) for index in range(count))

    offset = 0
    for line in expected:
        stop = offset + len(line)
        times = [matches[index] for index in range(offset, stop) if index in matches]
        offset = stop
        if times and len(times) >= len(line) * minimum_coverage and times[-1][1] > times[0][0]:
            yield times[0][0], times[-1][1]
        else:
            yield None
