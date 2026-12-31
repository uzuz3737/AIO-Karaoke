"""Prepare a vocal stem and lyric transcript for the selected local MFA model."""

from itertools import groupby
from pathlib import Path
import subprocess
import sys
import unicodedata


def dictionary_tokens(word, vocabulary, max_length):
    """Prefer segmentation with the fewest out-of-dictionary characters."""
    size = len(word)
    best = [(0, 0)] * (size + 1)
    ends = [size] * size
    for start in range(size - 1, -1, -1):
        missing, count = best[start + 1]
        best[start] = (missing + 1, count + 1)
        ends[start] = start + 1
        for end in range(min(size, start + max_length), start, -1):
            if word[start:end] not in vocabulary:
                continue
            missing, count = best[end]
            candidate = (missing, count + 1)
            if candidate < best[start]:
                best[start], ends[start] = candidate, end
    start = 0
    while start < size:
        end = ends[start]
        segment = word[start:end]
        yield vocabulary.get(segment, segment)
        start = end


def tokenize(text, language, dictionary):
    if language == "th":
        from pythainlp.tokenize import word_tokenize

        return " ".join(word_tokenize(text, keep_whitespace=False))
    if language not in {"ja", "zh"}:
        return text

    # The Japanese and Mandarin dictionaries include words in the original
    # scripts, so their own vocabulary can segment unspaced lyric lines.
    vocabulary = {}
    with Path(dictionary).open(encoding="utf-8-sig") as stream:
        for line in stream:
            entry = line.split(maxsplit=1)
            if entry:
                vocabulary.setdefault(unicodedata.normalize("NFKC", entry[0]).casefold(), entry[0])
    max_length = min(max(map(len, vocabulary), default=1), 48)
    text = unicodedata.normalize("NFKC", text).casefold()
    tokens = []
    for is_word, group in groupby(text, lambda char: unicodedata.category(char)[0] in "LMN"):
        if is_word:
            tokens.extend(dictionary_tokens("".join(group), vocabulary, max_length))
    return " ".join(tokens)


def run_tool(args):
    try:
        return subprocess.run(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace", check=False,
        )
    except OSError as exc:
        raise SystemExit(f"Could not start {args[0]}. {exc}") from None


def stop_with_error(result, step, advice=None):
    reason = f"exited with code {result.returncode}" if result.returncode else "produced no subtitles"
    message = f"{step} {reason}."
    lines = result.stdout.strip().splitlines()
    if lines:
        message += "\n" + "\n".join(lines[-6:])[-2400:]
    if advice:
        message += "\n" + advice
    raise SystemExit(message)


def run_pretokenized_cli(args):
    from montreal_forced_aligner.command_line import align_one, mfa_cli
    from montreal_forced_aligner.data import Language
    from montreal_forced_aligner.tokenization.simple import SimpleTokenizer

    original = align_one.tokenize_utterance_text

    def normalize(text, lexicon, tokenizer=None, g2p_model=None, language=Language.unknown):
        # MFA 3.3 expects two values for language-specific tokenizers, but
        # --no_tokenization supplies SimpleTokenizer, which returns three.
        if isinstance(tokenizer, SimpleTokenizer):
            language = Language.unknown
        return original(text, lexicon, tokenizer, g2p_model, language=language)

    align_one.tokenize_utterance_text = normalize
    mfa_cli(args=args, prog_name="mfa")


def main(source, transcript, output, language, acoustic, dictionary, clip_start=None, clip_end=None):
    path = Path(transcript)
    words = tokenize(path.read_text(encoding="utf-8"), language, dictionary)
    path.write_text(words, encoding="utf-8")
    vocal = path.with_name("vocals-16k.wav")
    seek, length = [], []
    if clip_start is not None:
        start, end = int(clip_start), int(clip_end)
        seek = ["-ss", f"{start / 1000:.3f}"]
        length = ["-t", f"{(end - start) / 1000:.3f}"]
    converted = run_tool([
        "ffmpeg", "-nostdin", "-loglevel", "error", *seek, "-i", source, *length,
        "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(vocal),
    ])
    if converted.returncode:
        stop_with_error(converted, "Preparing the vocal stem")

    command = [
        sys.executable, str(Path(__file__).resolve()), "--mfa-cli",
        "align_one", str(vocal), str(path), dictionary, acoustic, output,
        "--output_format", "json", "--no_tokenization",
    ]
    aligned = run_tool(command)
    if not aligned.returncode and Path(output).is_file():
        return
    if "could not align the file with the current beam size" in " ".join(aligned.stdout.lower().split()):
        # MFA recommends a wider beam for difficult single-file alignments, including singing.
        Path(output).unlink(missing_ok=True)
        aligned = run_tool([*command, "--beam", "100", "--retry_beam", "400"])
        if not aligned.returncode and Path(output).is_file():
            return
        advice = "Check that the vocal stem is audible and the lyrics match the recording in singing order."
        stop_with_error(aligned, "Montreal Forced Aligner retry", advice)
    stop_with_error(aligned, "Montreal Forced Aligner")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--mfa-cli"]:
        run_pretokenized_cli(sys.argv[2:])
    else:
        main(*sys.argv[1:])
