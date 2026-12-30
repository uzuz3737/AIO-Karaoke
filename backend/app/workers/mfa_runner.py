"""Tokenize Thai before passing a single vocal stem to Montreal Forced Aligner."""

from pathlib import Path
import subprocess
import sys

from pythainlp.tokenize import word_tokenize


def main(source, transcript, output):
    path = Path(transcript)
    words = word_tokenize(path.read_text(encoding="utf-8"), keep_whitespace=False)
    path.write_text(" ".join(words), encoding="utf-8")
    vocal = path.with_name("vocals-16k.wav")
    subprocess.run([
        "ffmpeg", "-nostdin", "-loglevel", "error", "-i", source,
        "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(vocal),
    ], check=True)
    subprocess.run([
        "mfa", "align_one", str(vocal), str(path), "thai_mfa", "thai_mfa", output,
        "--output_format", "json", "--no_tokenization",
    ], check=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
