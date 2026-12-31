import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Captions, ChevronLeft, ChevronRight, Download, Minus, Pencil, Plus } from "lucide-react";
import { api } from "../lib/api";
import { formatDuration } from "../lib/format";
import { cueIndexAt, wordFill, wordIndexAt, type LyricsTrack } from "../lib/lyrics";
import type { Recording } from "../types";
import KaraokeWords from "./KaraokeWords";

const PAGE_SIZE = 5;
const MAX_OFFSET = 30000;

function cueTime(ms: number) {
  const time = Math.max(0, Math.round(ms));
  return formatDuration(time / 1000) + "." + String(time % 1000).padStart(3, "0");
}

export default function LyricsTiming({
  track,
  recording,
  exportUrl,
  description,
  busy,
  pauseStage,
  edit,
  save,
}: {
  track: LyricsTrack;
  recording: Recording;
  exportUrl: string;
  description: string;
  busy: boolean;
  pauseStage: () => void;
  edit: () => void;
  save: (offset: number) => void;
}) {
  const [offset, setOffset] = useState(String(track.offset_ms));
  const [time, setTime] = useState(0);
  const audio = useRef<HTMLAudioElement>(null);
  useEffect(() => setOffset(String(track.offset_ms)), [track]);
  const numericOffset = Number(offset);
  const offsetValid =
    offset.trim() !== "" &&
    Number.isInteger(numericOffset) &&
    Math.abs(numericOffset) <= MAX_OFFSET;
  const previewOffset = offsetValid ? numericOffset : track.offset_ms;
  const activeIndex = cueIndexAt(track.cues, time - previewOffset);
  const nextIndex =
    activeIndex < 0 ? track.cues.findIndex((cue) => cue.start_ms > time - previewOffset) : -1;
  const cursor = activeIndex >= 0 ? activeIndex : nextIndex < 0 ? track.cues.length - 1 : nextIndex;
  const pageStart = Math.floor(cursor / PAGE_SIZE) * PAGE_SIZE;
  const page = track.cues.slice(pageStart, pageStart + PAGE_SIZE);
  const displayCue = track.cues[activeIndex];
  const wordIndex = wordIndexAt(displayCue, time - previewOffset);
  const word = displayCue?.words?.[wordIndex];

  function seek(index: number) {
    const cue = track.cues[index];
    if (!cue) return;
    const target = Math.max(0, cue.start_ms + previewOffset);
    if (audio.current) audio.current.currentTime = target / 1000;
    setTime(target);
  }

  function adjust(delta: number) {
    setOffset(String(Math.max(-MAX_OFFSET, Math.min(MAX_OFFSET, previewOffset + delta))));
  }

  return (
    <>
      <div className="lyrics-timing-top">
        <div>
          <h3>Preview &amp; timing</h3>
          <p>{description}</p>
        </div>
        <div className="lyrics-icon-actions">
          <button
            type="button"
            className="icon-btn"
            aria-label="Edit cues"
            title="Edit cues"
            onClick={edit}
          >
            <Pencil size={16} />
          </button>
          <a
            className="icon-btn"
            aria-label="Export WebVTT"
            title="Export WebVTT"
            href={exportUrl}
            download
          >
            <Download size={17} />
          </a>
        </div>
      </div>
      <div className="lyrics-monitor">
        <Captions size={18} aria-hidden="true" />
        <p
          dir="auto"
          style={{ "--karaoke-fill": wordFill(word, time - previewOffset) } as CSSProperties}
        >
          {displayCue ? (
            <KaraokeWords
              cue={displayCue}
              wordIndex={wordIndex}
              singing={!!word && time - previewOffset < word.end_ms}
            />
          ) : (
            "Select a cue to preview it here."
          )}
        </p>
      </div>
      {recording.normalized_path && (
        <audio
          ref={audio}
          controls
          preload="metadata"
          aria-label="Recording preview"
          src={api.audioUrl(recording.id, "normalized")}
          onPlay={pauseStage}
          onTimeUpdate={(event) => setTime(event.currentTarget.currentTime * 1000)}
          onSeeked={(event) => setTime(event.currentTarget.currentTime * 1000)}
        />
      )}
      <div className="lyrics-cue-nav">
        <span>
          {pageStart + 1}–{pageStart + page.length} of {track.cues.length} cues
        </span>
        <div className="lyrics-icon-actions">
          <button
            type="button"
            className="icon-btn icon-btn-sm"
            aria-label="Previous cues"
            disabled={pageStart === 0}
            onClick={() => seek(pageStart - PAGE_SIZE)}
          >
            <ChevronLeft size={17} />
          </button>
          <button
            type="button"
            className="icon-btn icon-btn-sm"
            aria-label="Next cues"
            disabled={pageStart + page.length === track.cues.length}
            onClick={() => seek(pageStart + PAGE_SIZE)}
          >
            <ChevronRight size={17} />
          </button>
        </div>
      </div>
      <ol className="lyrics-cues" start={pageStart + 1} aria-label="Saved subtitle cues">
        {page.map((cue, index) => {
          const position = pageStart + index;
          return (
            <li key={position}>
              <button
                type="button"
                aria-current={position === activeIndex ? "true" : undefined}
                onClick={() => seek(position)}
              >
                <span className="mono">{cueTime(cue.start_ms + previewOffset)}</span>
                <span>{cue.text}</span>
              </button>
            </li>
          );
        })}
      </ol>
      {!!track.unmatched_lines?.length && (
        <details className="lyrics-review">
          <summary>{track.unmatched_lines.length} lines need review</summary>
          <pre className="lyrics-preview">{track.unmatched_lines.join("\n")}</pre>
        </details>
      )}
      <form
        className="lyrics-offset"
        onSubmit={(event) => {
          event.preventDefault();
          if (!busy && offsetValid && numericOffset !== track.offset_ms) save(numericOffset);
        }}
      >
        <label className="field-group" htmlFor="lyrics-offset">
          Timing offset (ms)
        </label>
        <div className="lyrics-offset-row">
          <button
            className="icon-btn"
            type="button"
            aria-label="Move subtitles 100 ms earlier"
            onClick={() => adjust(-100)}
            disabled={busy}
          >
            <Minus size={16} />
          </button>
          <input
            id="lyrics-offset"
            className="text-input mono"
            type="number"
            min={-MAX_OFFSET}
            max={MAX_OFFSET}
            step={1}
            required
            value={offset}
            disabled={busy}
            onChange={(event) => setOffset(event.target.value)}
          />
          <button
            className="icon-btn"
            type="button"
            aria-label="Move subtitles 100 ms later"
            onClick={() => adjust(100)}
            disabled={busy}
          >
            <Plus size={16} />
          </button>
          <button
            className="btn btn-secondary btn-sm"
            disabled={busy || !offsetValid || numericOffset === track.offset_ms}
          >
            Save timing
          </button>
        </div>
        <small>Positive values show subtitles later.</small>
      </form>
    </>
  );
}
