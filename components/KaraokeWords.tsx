import { Fragment } from "react";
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
  if (!cue.words?.length) return cue.text;
  // The backend uses Unicode code-point offsets, while JS strings use UTF-16.
  const characters = Array.from(cue.text);
  let end = 0;
  return (
    <>
      {cue.words.map((word, index) => {
        const gap = characters.slice(end, word.start_char).join("");
        const text = characters.slice(word.start_char, word.end_char).join("");
        end = word.end_char;
        return (
          <Fragment key={word.start_char}>
            {gap}
            <span
              className="karaoke-word"
              data-sung={index <= wordIndex}
              data-current={index === wordIndex && singing}
            >
              {text}
            </span>
          </Fragment>
        );
      })}
      {characters.slice(end).join("")}
    </>
  );
}
