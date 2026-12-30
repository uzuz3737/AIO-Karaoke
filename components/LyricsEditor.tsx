import { useEffect, useState } from "react";
import { API_URL, requestJson } from "../lib/api";
import { formatDuration } from "../lib/format";
import { editableWebVtt, type LyricsTrack } from "../lib/lyrics";
import type { ProcessingJob, Recording } from "../types";
import Modal from "./Modal";

type Match = {
  id: number;
  trackName: string;
  artistName: string;
  duration: number;
  syncedLyrics: string;
};
type Tab = "import" | "search" | "transcribe";
const sourceLabels: Record<LyricsTrack["provider"], string> = {
  import: "Local timed text",
  lrclib: "LRCLIB",
  "faster-whisper": "ASR draft",
  youtube: "YouTube captions",
  "youtube-auto": "YouTube auto-captions",
};

export default function LyricsEditor({
  recording,
  close,
  changed,
  jobQueued,
}: {
  recording: Recording;
  close: () => void;
  changed: () => void;
  jobQueued: (job: ProcessingJob) => void;
}) {
  const [track, setTrack] = useState<LyricsTrack | null>(null);
  const [tab, setTab] = useState<Tab>("import");
  const [title, setTitle] = useState(recording.title);
  const [artist, setArtist] = useState(recording.artist);
  const [draft, setDraft] = useState("");
  const [matches, setMatches] = useState<Match[] | null>(null);
  const [candidate, setCandidate] = useState<Match | null>(null);
  const [language, setLanguage] = useState("");
  const [replace, setReplace] = useState(false);
  const [offset, setOffset] = useState("0");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const root = "/api/recordings/" + recording.id;
  const lyricsUrl = root + "/lyrics";

  useEffect(() => {
    const controller = new AbortController();
    requestJson<LyricsTrack | null>(
      lyricsUrl,
      { signal: controller.signal },
      "Could not load lyrics.",
    )
      .then((saved) => {
        setTrack(saved);
        setOffset(String(saved?.offset_ms ?? 0));
      })
      .catch((err) => {
        if (!controller.signal.aborted) setError(err.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, [lyricsUrl]);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    setStatus("");
    try {
      await action();
    } catch (err) {
      setStatus("");
      setError(err instanceof Error ? err.message : "Could not update lyrics.");
    } finally {
      setBusy(false);
    }
  }

  async function save(text: string, match?: Match) {
    const saved = await requestJson<LyricsTrack>(
      lyricsUrl,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, provider: match ? "lrclib" : "import", source_id: match?.id }),
      },
      "Could not save timed lyrics.",
    );
    setTrack(saved);
    setOffset(String(saved.offset_ms));
    setStatus("Subtitles saved.");
    changed();
  }

  async function importYouTube() {
    setStatus("Checking YouTube captions…");
    const saved = await requestJson<LyricsTrack>(
      lyricsUrl + "/youtube",
      { method: "POST" },
      "Could not import YouTube captions.",
    );
    setTrack(saved);
    setOffset(String(saved.offset_ms));
    setStatus("YouTube captions imported.");
    changed();
  }

  return (
    <Modal title="Lyrics and subtitles" close={close}>
      <h3>{recording.title}</h3>
      {track && (
        <section className="lyrics-saved">
          <p>
            {track.cues.length} cues · {sourceLabels[track.provider]}
            {track.language && ` (${track.language})`}
          </p>
          <div className="row-tools">
            <a
              className="btn btn-secondary btn-sm"
              href={API_URL + root + "/subtitles.vtt"}
              download
            >
              Export WebVTT
            </a>
            <button
              className="btn btn-secondary btn-sm"
              onClick={() => {
                setDraft(editableWebVtt(track));
                setTab("import");
              }}
            >
              Edit cues
            </button>
          </div>
          <form
            className="lyrics-offset"
            onSubmit={(event) => {
              event.preventDefault();
              void run(async () => {
                const saved = await requestJson<LyricsTrack>(
                  lyricsUrl,
                  {
                    method: "PATCH",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ offset_ms: Number(offset) }),
                  },
                  "Could not adjust subtitle timing.",
                );
                setTrack(saved);
                setOffset(String(saved.offset_ms));
                setStatus("Subtitle timing updated.");
                changed();
              });
            }}
          >
            <label htmlFor="lyrics-offset">Timing offset (ms)</label>
            <div className="row-tools">
              <input
                id="lyrics-offset"
                className="text-input"
                type="number"
                min={-30000}
                max={30000}
                step={1}
                value={offset}
                required
                onChange={(event) => setOffset(event.target.value)}
              />
              <button className="btn btn-secondary btn-sm" disabled={busy}>
                Save timing
              </button>
            </div>
            <small>Positive values show subtitles later.</small>
          </form>
        </section>
      )}
      <div className="tabs">
        {(
          [
            ["import", "Import / edit"],
            ["search", "Find lyrics"],
            ["transcribe", "Transcribe"],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            aria-pressed={tab === id}
            onClick={() => {
              setError("");
              setTab(id);
            }}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "import" && (
        <form
          className="settings-form"
          onSubmit={(event) => {
            event.preventDefault();
            void run(() => save(draft));
          }}
        >
          {recording.source_url && !track && (
            <button
              type="button"
              className="btn btn-secondary"
              disabled={busy}
              onClick={() => void run(importYouTube)}
            >
              Import YouTube captions
            </button>
          )}
          <label className="field-group">
            Open LRC, SRT or WebVTT
            <input
              type="file"
              accept=".lrc,.srt,.vtt,text/plain,text/vtt"
              disabled={busy}
              onChange={async (event) => {
                const file = event.target.files?.[0];
                if (!file) return;
                if (file.size > 300_000) {
                  setError("Choose a subtitle file smaller than 300 KB.");
                  return;
                }
                try {
                  setDraft(await file.text());
                  setError("");
                } catch {
                  setError("Could not read the subtitle file.");
                }
              }}
            />
          </label>
          <label className="field-group">
            Timed lyrics
            <textarea
              className="text-input lyrics-text"
              value={draft}
              rows={7}
              maxLength={300000}
              placeholder="Paste LRC, SRT or WebVTT"
              onChange={(event) => setDraft(event.target.value)}
            />
          </label>
          <button className="btn btn-primary" disabled={busy || !draft.trim()}>
            {track ? "Replace timed lyrics" : "Save timed lyrics"}
          </button>
        </form>
      )}

      {tab === "search" && (
        <>
          <form
            className="settings-form"
            onSubmit={(event) => {
              event.preventDefault();
              setCandidate(null);
              setMatches(null);
              const query = new URLSearchParams({ title: title.trim(), artist: artist.trim() });
              void run(async () =>
                setMatches(
                  await requestJson<Match[]>(
                    lyricsUrl + "/search?" + query,
                    {},
                    "Lyrics search failed.",
                  ),
                ),
              );
            }}
          >
            <label className="field-group">
              Song title
              <input
                className="text-input"
                maxLength={250}
                value={title}
                required
                onChange={(event) => setTitle(event.target.value)}
              />
            </label>
            <label className="field-group">
              Artist
              <input
                className="text-input"
                maxLength={250}
                value={artist}
                onChange={(event) => setArtist(event.target.value)}
              />
            </label>
            <button className="btn btn-primary" disabled={busy || !title.trim()}>
              Search LRCLIB
            </button>
          </form>
          {matches?.length === 0 && (
            <p>No timed versions found. Try the original title and artist.</p>
          )}
          {matches && matches.length > 0 && (
            <div className="lyrics-matches">
              <small>
                {recording.duration
                  ? "Recording length " + formatDuration(recording.duration) + ". "
                  : ""}
                Choose the version that matches your recording.
              </small>
              {matches.map((match) => (
                <button
                  className="btn btn-secondary btn-sm"
                  type="button"
                  key={match.id}
                  aria-pressed={candidate?.id === match.id}
                  onClick={() => setCandidate(match)}
                >
                  {match.trackName} · {match.artistName} · {formatDuration(match.duration)}
                </button>
              ))}
            </div>
          )}
          {candidate && (
            <>
              <pre className="lyrics-preview">
                {candidate.syncedLyrics.split("\n").slice(0, 7).join("\n")}
              </pre>
              <button
                className="btn btn-primary"
                disabled={busy}
                onClick={() => void run(() => save(candidate.syncedLyrics, candidate))}
              >
                {track ? "Replace with this version" : "Save this version"}
              </button>
            </>
          )}
        </>
      )}

      {tab === "transcribe" && (
        <form
          className="settings-form"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              const job = await requestJson<ProcessingJob>(
                lyricsUrl + "/transcribe",
                {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({
                    language: language.trim().toLowerCase() || null,
                    replace,
                  }),
                },
                "Could not queue transcription.",
              );
              jobQueued(job);
            });
          }}
        >
          <p>
            Faster-whisper transcribes the prepared vocal stem on this server. The first run
            downloads its model. Sung words and timing may need correction.
          </p>
          {!recording.vocals_path && <p>Prepare the song before transcribing.</p>}
          <label className="field-group">
            Language code (optional)
            <input
              className="text-input"
              placeholder="Auto detect, or enter th, en, ja…"
              value={language}
              maxLength={3}
              pattern="[A-Za-z]{2,3}"
              onChange={(event) => setLanguage(event.target.value)}
            />
          </label>
          {track && (
            <label className="lyrics-replace">
              <input
                type="checkbox"
                checked={replace}
                onChange={(event) => setReplace(event.target.checked)}
              />{" "}
              Replace saved lyrics after transcription succeeds
            </label>
          )}
          <button
            className="btn btn-primary"
            disabled={busy || !recording.vocals_path || (!!track && !replace)}
          >
            Queue transcription
          </button>
          <small>Install lyric transcription in Settings → Components.</small>
        </form>
      )}
      {status && <p role="status">{status}</p>}
      {error && (
        <p role="alert" className="notice notice-error">
          {error}
        </p>
      )}
    </Modal>
  );
}
