export type WordTiming = { start_ms: number; end_ms: number; start_char: number; end_char: number };
export type Cue = { start_ms: number; end_ms: number; text: string; words?: WordTiming[] };

export type LyricsTrack = {
  provider: "import" | "lrclib" | "faster-whisper" | "youtube" | "youtube-auto" | "qwen" | "mfa" | "audioshake";
  language: string | null;
  source_id: number | null;
  offset_ms: number;
  cues: Cue[];
  unmatched_lines?: string[];
  attribution?: string | null;
  alignment_model?: string | null;
  alignment_models_used?: string[];
  estimated_cue_count?: number;
  whisper_device?: "cpu" | "cuda" | "mps" | null;
};

export function cueIndexAt(cues: Cue[], time: number): number {
  let start = 0;
  let end = cues.length;
  while (start < end) {
    const middle = Math.floor((start + end) / 2);
    if (cues[middle].start_ms <= time) start = middle + 1;
    else end = middle;
  }
  for (let index = start - 1; index >= 0; index--) {
    if (cues[index].end_ms > time) return index;
  }
  return -1;
}

export function wordIndexAt(cue: Cue | undefined, timeMs: number): number {
  const words = cue?.words;
  if (!words) return -1;
  let index = words.length - 1;
  while (index >= 0 && words[index].start_ms > timeMs) index--;
  return index;
}

export function wordFill(word: WordTiming | undefined, timeMs: number): string {
  const fraction = word ? (timeMs - word.start_ms) / (word.end_ms - word.start_ms) : 0;
  return Math.round(Math.min(1, Math.max(0, fraction)) * 1000) / 10 + "%";
}

export function editableWebVtt(track: LyricsTrack): string {
  function time(milliseconds: number) {
    const seconds = Math.floor(milliseconds / 1000);
    const parts = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60];
    return (
      parts.map((part) => String(part).padStart(2, "0")).join(":") +
      "." +
      String(milliseconds % 1000).padStart(3, "0")
    );
  }

  const cues = track.cues.filter((cue) => cue.end_ms + track.offset_ms > 0);
  return (
    "WEBVTT\n\n" +
    cues
      .map((cue) => {
        const start = Math.max(0, cue.start_ms + track.offset_ms);
        const end = cue.end_ms + track.offset_ms;
        const text = cue.text
          .replaceAll("&", "&amp;")
          .replaceAll("<", "&lt;")
          .replaceAll(">", "&gt;");
        return time(start) + " --> " + time(end) + "\n" + text;
      })
      .join("\n\n")
  );
}
