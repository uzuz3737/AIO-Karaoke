import { Fragment, useMemo } from "react";
import type { Cue } from "../lib/lyrics";

export default function KaraokeWords({
  cue,
  wordIndex,
  singing,
}: {
  cue: Cue;
  wordIndex: number;
  singing: boolean;
}) {
  const { words, tail } = useMemo(() => {
    if (!cue.words?.length) return { words: [], tail: cue.text };
    // The backend uses Unicode code-point offsets, while JS strings use UTF-16.
    const characters = Array.from(cue.text);
    // Use the browser's first-strong-direction algorithm without changing the
    // bidirectional ordering of the visible lyric, including mixed-script lines.
    const probe =
      typeof document !== "undefined" && CSS.supports("selector(:dir(rtl))")
        ? document.createElement("bdi")
        : null;
    let end = 0;
    const words = cue.words.map(({ start_char, end_char }) => {
      const gap = characters.slice(end, start_char).join("");
      const text = characters.slice(start_char, end_char).join("");
      end = end_char;
      if (probe) probe.textContent = text;
      return { start: start_char, gap, text, rtl: probe?.matches(":dir(rtl)") ?? false };
    });
    return { words, tail: characters.slice(end).join("") };
  }, [cue]);
  if (!words.length) return tail;
  return (
    <>
      {words.map(({ start, gap, text, rtl }, index) => (
        <Fragment key={start}>
          {gap}
          <span
            className="karaoke-word"
            data-rtl={rtl}
            data-sung={index <= wordIndex}
            data-current={index === wordIndex && singing}
          >
            {text}
          </span>
        </Fragment>
      ))}
      {tail}
    </>
  );
}
