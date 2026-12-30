import { useEffect, useState } from "react";
import { API_URL, requestJson } from "../lib/api";
import { formatDuration } from "../lib/format";
import { editableWebVtt, type LyricsTrack } from "../lib/lyrics";
import type { ProcessingJob, Recording } from "../types";
import Modal from "./Modal";

type Tab = "import" | "align" | "transcribe";
type AlignmentModel = { id: string; label: string; language: string; installed: boolean };
type LyricsOptions = {
  whisper: boolean;
  qwen: boolean;
  mfa: boolean;
  audioshake: boolean;
  musixmatch: boolean;
  mfa_models: AlignmentModel[];
};
type LyricsEngine = "whisper" | "whisper-large" | "qwen" | "mfa" | "audioshake";
type LyricReference = {
  id?: number;
  title: string;
  artist: string;
  text: string;
  attribution: string | null;
  album?: string | null;
  duration?: number | null;
};
type LyricSource = "lrclib" | "musixmatch";
type YouTubeTrack = { id: string; language: string; automatic: boolean; name: string | null };

const sourceLabels: Record<LyricsTrack["provider"], string> = {
  import: "Local timed text",
  lrclib: "LRCLIB",
  "faster-whisper": "ASR draft",
  youtube: "YouTube captions",
  "youtube-auto": "YouTube auto-captions",
  qwen: "Qwen transcription draft",
  mfa: "Local forced alignment",
  audioshake: "AudioShake",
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
  const [draft, setDraft] = useState("");
  const [youtubeTracks, setYouTubeTracks] = useState<YouTubeTrack[] | null>(null);
  const [youtubeChoice, setYouTubeChoice] = useState("");
  const [language, setLanguage] = useState("");
  const [options, setOptions] = useState<LyricsOptions | null>(null);
  const [transcriber, setTranscriber] = useState<LyricsEngine>("whisper");
  const [alignmentModel, setAlignmentModel] = useState("");
  const [aligner, setAligner] = useState<LyricsEngine>("mfa");
  const [reference, setReference] = useState("");
  const [lyricSource, setLyricSource] = useState<LyricSource>("lrclib");
  const [matches, setMatches] = useState<LyricReference[] | null>(null);
  const [preview, setPreview] = useState<LyricReference | null>(null);
  const [attribution, setAttribution] = useState("");
  const [lookupTitle, setLookupTitle] = useState(recording.title);
  const [lookupArtist, setLookupArtist] = useState(recording.artist);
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
    requestJson<LyricsOptions>("/api/recordings/lyrics/options", { signal: controller.signal })
      .then(setOptions)
      .catch(() => {});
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

  async function save(text: string) {
    const saved = await requestJson<LyricsTrack>(
      lyricsUrl,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      },
      "Could not save timed lyrics.",
    );
    setTrack(saved);
    setOffset(String(saved.offset_ms));
    setStatus("Subtitles saved.");
    changed();
  }

  async function loadYouTube() {
    setStatus("Checking YouTube caption languages…");
    const tracks = await requestJson<YouTubeTrack[]>(lyricsUrl + "/youtube");
    setYouTubeTracks(tracks);
    setYouTubeChoice(tracks.find((item) => item.language === track?.language &&
      item.automatic === (track.provider === "youtube-auto"))?.id ?? tracks[0]?.id ?? "");
    setStatus("");
  }

  async function importYouTube() {
    setStatus("Checking YouTube captions…");
    const saved = await requestJson<LyricsTrack>(
      lyricsUrl + "/youtube",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ track: youtubeChoice, replace: !!track }),
      },
      "Could not import YouTube captions.",
    );
    setTrack(saved);
    setOffset(String(saved.offset_ms));
    setStatus("YouTube captions imported.");
    changed();
  }

  async function fetchLyrics() {
    setMatches(null);
    setPreview(null);
    setStatus("Fetching lyrics…");
    const params = new URLSearchParams({ title: lookupTitle.trim(), artist: lookupArtist.trim() });
    const source = lyricSource === "musixmatch" ? "/licensed?" : "/reference?";
    const found = lyricSource === "musixmatch"
      ? [await requestJson<LyricReference>(lyricsUrl + source + params, {}, "Could not fetch lyrics.")]
      : await requestJson<LyricReference[]>(lyricsUrl + source + params, {}, "Could not fetch lyrics.");
    setMatches(found);
    setPreview(found[0] ?? null);
    setStatus("");
  }

  const engine = tab === "align" ? aligner : transcriber;
  const models = options?.mfa_models ?? [];
  const savedModel = models.find((item) => item.id === track?.alignment_model);
  const selectedModel = models.find((item) => item.id === alignmentModel) ?? savedModel;
  const enabled = options?.[engine === "whisper-large" ? "whisper" : engine];
  const canFetchLyrics = !busy && !!lookupTitle.trim() &&
    (lyricSource === "lrclib" || !!lookupArtist.trim());
  async function queueLyrics() {
    const job = await requestJson<ProcessingJob>(
      lyricsUrl + "/transcribe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          engine, replace, allow_cloud: engine === "audioshake",
          language: engine === "mfa" ? selectedModel?.language : language.trim().toLowerCase() || null,
          alignment_model: engine === "mfa" ? selectedModel?.id : null,
          text: tab === "align" ? reference.trim() : null,
          attribution: tab === "align" ? attribution || null : null,
        }),
      },
      "Could not queue the lyrics job.",
    );
    jobQueued(job);
  }

  return (
    <Modal title="Lyrics and subtitles" close={close}>
      <h3>{recording.title}</h3>
      {track && (
        <section className="lyrics-saved">
          <p>
            {track.cues.length} cues · {sourceLabels[track.provider]}
            {savedModel ? ` · ${savedModel.label}` : track.language && ` (${track.language})`}
            {track.attribution && <small> · {track.attribution}</small>}
          </p>
          {!!track.unmatched_lines?.length && (
            <details>
              <summary>{track.unmatched_lines.length} lines need review</summary>
              <pre className="lyrics-preview">{track.unmatched_lines.join("\n")}</pre>
            </details>
          )}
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
            ["align", "Align lyrics"],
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
          {recording.source_url && (
            <div className="row-tools">
              {youtubeTracks === null ? (
                <button type="button" className="btn btn-secondary" disabled={busy}
                  onClick={() => void run(loadYouTube)}>
                  YouTube captions
                </button>
              ) : youtubeTracks.length === 0 ? (
                <small>No caption tracks available on YouTube.</small>
              ) : (
                <>
                  <label>
                    Caption language
                    <select value={youtubeChoice} onChange={(event) => setYouTubeChoice(event.target.value)}>
                      {youtubeTracks.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.name || item.language} ({item.language}){item.automatic ? " · Auto" : ""}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button type="button" className="btn btn-secondary" disabled={busy || !youtubeChoice}
                    onClick={() => void run(importYouTube)}>
                    {track ? "Replace saved subtitles" : "Import captions"}
                  </button>
                </>
              )}
            </div>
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

      {(tab === "align" || tab === "transcribe") && (
        <form className="settings-form" onSubmit={(event) => {
          event.preventDefault();
          void run(queueLyrics);
        }}>
          <label className="field-group">
            Engine
            {tab === "align" ? (
              <select className="text-input" value={aligner}
                onChange={(event) => setAligner(event.target.value as LyricsEngine)}>
                <option value="mfa">Local lyric alignment</option>
                <option value="audioshake">AudioShake (cloud)</option>
              </select>
            ) : (
              <select className="text-input" value={transcriber}
                onChange={(event) => setTranscriber(event.target.value as LyricsEngine)}>
                <option value="whisper">Faster-whisper Small (local)</option>
                <option value="whisper-large">Faster-whisper Large v3 (local)</option>
                <option value="qwen">Qwen3-ASR 1.7B (local singing draft)</option>
                <option value="audioshake">AudioShake (cloud)</option>
              </select>
            )}
          </label>
          {tab === "align" && (
            <>
              <details>
                <summary>Fetch lyrics</summary>
                <div className="settings-form">
                  {options?.musixmatch && (
                    <label className="field-group">
                      Lyrics source
                      <select className="text-input" value={lyricSource}
                        onChange={(event) => {
                          setLyricSource(event.target.value as LyricSource);
                          setMatches(null);
                          setPreview(null);
                        }} disabled={busy}>
                        <option value="lrclib">LRCLIB</option>
                        <option value="musixmatch">Musixmatch</option>
                      </select>
                    </label>
                  )}
                  <div className="row-tools" onKeyDown={(event) => {
                    if (event.key === "Enter" && (event.target as HTMLElement).tagName === "INPUT") {
                      event.preventDefault();
                      if (canFetchLyrics) void run(fetchLyrics);
                    }
                  }}>
                    <input className="text-input" aria-label="Song title" placeholder="Song title"
                      value={lookupTitle} maxLength={250} disabled={busy}
                      onChange={(event) => setLookupTitle(event.target.value)} />
                    <input className="text-input" aria-label="Artist" placeholder="Artist"
                      value={lookupArtist} maxLength={250} disabled={busy}
                      onChange={(event) => setLookupArtist(event.target.value)} />
                    <button type="button" className="btn btn-secondary"
                      disabled={!canFetchLyrics}
                      onClick={() => void run(fetchLyrics)}>Search lyrics</button>
                  </div>
                  {matches?.length === 0 && <p>No matching lyrics found. Try another title or artist.</p>}
                  {!!matches?.length && (
                    <div className="lyrics-matches" aria-label="Lyric matches">
                      {matches.map((match) => (
                        <button type="button" key={match.id ?? match.title}
                          className="btn btn-secondary btn-sm" aria-pressed={preview === match}
                          onClick={() => setPreview(match)}>
                          {[match.title, match.artist, match.album,
                            match.duration ? formatDuration(match.duration) : null].filter(Boolean).join(" · ")}
                        </button>
                      ))}
                    </div>
                  )}
                  {preview && (
                    <>
                      <pre className="lyrics-preview">{preview.text}</pre>
                      <button type="button" className="btn btn-secondary" disabled={busy}
                        onClick={() => {
                          setReference(preview.text);
                          setAttribution(preview.attribution ?? (lyricSource === "lrclib" ? "LRCLIB" : "Musixmatch"));
                          setStatus("Lyrics added to the alignment draft.");
                        }}>
                        {reference.trim() ? "Replace draft lyrics" : "Use these lyrics"}
                      </button>
                    </>
                  )}
                </div>
              </details>
              <label className="field-group">
                Lyrics in singing order
                <textarea className="text-input lyrics-text" rows={6} maxLength={20000}
                  value={reference} onChange={(event) => setReference(event.target.value)}
                  placeholder="Paste one line per cue. Include repeated choruses." />
              </label>
            </>
          )}
          {engine === "mfa" && (
            <>
              <label className="field-group">
                Alignment model
                <select className="text-input" value={selectedModel?.id ?? ""}
                  onChange={(event) => setAlignmentModel(event.target.value)}>
                  <option value="" disabled>Choose a language or accent</option>
                  {models.map((model) => (
                    <option key={model.id} value={model.id}>
                      {model.label}{model.installed ? " · Downloaded" : ""}
                    </option>
                  ))}
                </select>
              </label>
              {selectedModel && !selectedModel.installed && (
                <small>This model will download on first use and stay on the server.</small>
              )}
            </>
          )}
          {engine !== "mfa" && (
            <label className="field-group">
              Language code (optional)
              <input className="text-input" placeholder="Auto detect, or enter th, en, ja…"
                value={language} maxLength={3} pattern="[A-Za-z]{2,3}"
                onChange={(event) => setLanguage(event.target.value)} />
            </label>
          )}
          {engine === "audioshake" && (
            <small>Uploads the vocal stem and supplied lyrics to AudioShake. The request can use paid credits.</small>
          )}
          {engine === "qwen" && <small>Phrase timing is approximate. Review the draft before singing.</small>}
          {options && !enabled && <small>{engine === "audioshake"
            ? "Configure an AudioShake API key on the server."
            : "Install this component under Settings → Components."}</small>}
          {!recording.vocals_path && <small>Prepare the vocal stem first.</small>}
          {track && (
            <label className="lyrics-replace">
              <input type="checkbox" checked={replace}
                onChange={(event) => setReplace(event.target.checked)} />{" "}
              Replace saved subtitles when the job succeeds
            </label>
          )}
          <button className="btn btn-primary"
            disabled={busy || !enabled || !recording.vocals_path || (!!track && !replace) ||
              (tab === "align" && !reference.trim()) || (engine === "mfa" && !selectedModel)}>
            {engine === "audioshake" ? "Send to AudioShake" : tab === "align" ? "Align lyrics" : "Queue transcription"}
          </button>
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
