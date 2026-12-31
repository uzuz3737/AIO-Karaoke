import { useEffect, useRef, useState } from "react";
import { AlignLeft, Captions, FileUp, Mic, Timer } from "lucide-react";
import { API_URL, requestJson } from "../lib/api";
import { editableWebVtt, type LyricsTrack } from "../lib/lyrics";
import type { ProcessingJob, Recording } from "../types";
import LyricsLookup from "./LyricsLookup";
import LyricsTiming from "./LyricsTiming";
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
type YouTubeTrack = { id: string; language: string; automatic: boolean; name: string | null };

const languageNames = new Intl.DisplayNames(["en"], { type: "language" });

function captionLabel({ name, language, automatic }: YouTubeTrack) {
  let label = name;
  if (!label) {
    try {
      label = languageNames.of(language) ?? language;
    } catch {
      label = language;
    }
  }
  const languageLabel = label && label !== language ? `${label} (${language})` : language;
  return languageLabel + (automatic ? " · Auto" : "");
}

const modes = [
  { id: "import", label: "Import / edit", icon: FileUp },
  { id: "align", label: "Align lyrics", icon: AlignLeft },
  { id: "transcribe", label: "Transcribe", icon: Mic },
] as const;

const sourceLabels: Record<LyricsTrack["provider"], string> = {
  import: "Timed text",
  lrclib: "LRCLIB",
  "faster-whisper": "Faster-whisper",
  youtube: "YouTube captions",
  "youtube-auto": "YouTube auto-captions",
  qwen: "Qwen draft",
  mfa: "Local alignment",
  audioshake: "AudioShake",
};

export default function LyricsEditor({
  recording,
  close,
  changed,
  jobQueued,
  pauseStage,
}: {
  recording: Recording;
  close: () => void;
  changed: () => void;
  jobQueued: (job: ProcessingJob) => void;
  pauseStage: () => void;
}) {
  const [track, setTrack] = useState<LyricsTrack | null>(null);
  const [tab, setTab] = useState<Tab>("import");
  const [draft, setDraft] = useState("");
  const [fileName, setFileName] = useState("");
  const [youtubeTracks, setYouTubeTracks] = useState<YouTubeTrack[] | null>(null);
  const [youtubeChoice, setYouTubeChoice] = useState("");
  const [language, setLanguage] = useState("");
  const [options, setOptions] = useState<LyricsOptions | null>(null);
  const [optionsError, setOptionsError] = useState(false);
  const [transcriber, setTranscriber] = useState<LyricsEngine>("whisper");
  const [alignmentModel, setAlignmentModel] = useState("");
  const [aligner, setAligner] = useState<LyricsEngine>("mfa");
  const [reference, setReference] = useState("");
  const [attribution, setAttribution] = useState("");
  const [replace, setReplace] = useState(false);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const timedText = useRef<HTMLTextAreaElement>(null);
  const referenceText = useRef<HTMLTextAreaElement>(null);
  const timingPanel = useRef<HTMLElement>(null);
  const root = "/api/recordings/" + recording.id;
  const lyricsUrl = root + "/lyrics";
  const optionsUrl = "/api/recordings/lyrics/options";

  useEffect(() => {
    const controller = new AbortController();
    requestJson<LyricsTrack | null>(
      lyricsUrl,
      { signal: controller.signal },
      "Could not load lyrics.",
    )
      .then(setTrack)
      .catch((err) => {
        if (!controller.signal.aborted) setError(err.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    requestJson<LyricsOptions>(optionsUrl, { signal: controller.signal })
      .then(setOptions)
      .catch(() => {
        if (!controller.signal.aborted) setOptionsError(true);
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

  function published(saved: LyricsTrack, message: string) {
    setTrack(saved);
    setStatus(message);
    changed();
  }

  async function saveDraft() {
    const saved = await requestJson<LyricsTrack>(
      lyricsUrl,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: draft }),
      },
      "Could not save timed lyrics.",
    );
    published(saved, "Subtitles saved.");
  }

  async function saveTiming(offset_ms: number) {
    const saved = await requestJson<LyricsTrack>(
      lyricsUrl,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ offset_ms }),
      },
      "Could not adjust subtitle timing.",
    );
    published(saved, "Subtitle timing updated.");
  }

  async function loadYouTube() {
    setStatus("Checking YouTube caption languages…");
    const tracks = await requestJson<YouTubeTrack[]>(lyricsUrl + "/youtube");
    const prior =
      track &&
      tracks.find(
        (item) =>
          item.language === track.language &&
          item.automatic === (track.provider === "youtube-auto"),
      );
    setYouTubeTracks(tracks);
    setYouTubeChoice(prior?.id ?? tracks[0]?.id ?? "");
    setStatus("");
  }

  async function importYouTube() {
    setStatus("Importing YouTube captions…");
    const saved = await requestJson<LyricsTrack>(
      lyricsUrl + "/youtube",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ track: youtubeChoice, replace: !!track }),
      },
      "Could not import YouTube captions.",
    );
    published(saved, "YouTube captions imported.");
  }

  async function openSubtitleFile(file: File) {
    if (file.size > 300_000) throw new Error("Choose a subtitle file smaller than 300 KB.");
    setDraft(await file.text());
    setFileName(file.name);
    setStatus("Subtitle file added to the draft.");
  }

  const aligning = tab === "align";
  const engine = aligning ? aligner : transcriber;
  const models = options?.mfa_models ?? [];
  const savedModel = models.find((item) => item.id === track?.alignment_model);
  const selectedModelId = alignmentModel || track?.alignment_model || "";
  const selectedModel = models.find((item) => item.id === selectedModelId);
  const autoAlign = engine === "mfa" && selectedModelId === "auto";
  const fastAlign = engine === "mfa" && selectedModelId === "fast";
  const selectedEngineReady = fastAlign
    ? options?.whisper
    : options?.[engine === "whisper-large" ? "whisper" : engine] &&
      (!autoAlign || options?.whisper);
  const canQueue =
    !busy &&
    selectedEngineReady &&
    recording.vocals_path &&
    (!track || replace) &&
    (!aligning || reference.trim()) &&
    (engine !== "mfa" || autoAlign || fastAlign || selectedModel);
  const autoModels = track?.alignment_models_used
    ?.map((id) => models.find((model) => model.id === id)?.label)
    .filter(Boolean)
    .join(", ");
  const timingModel =
    track?.alignment_model === "auto"
      ? autoModels || "Auto-detect by section"
      : track?.alignment_model === "fast"
        ? "Fast timing"
        : (savedModel?.label ?? track?.language);
  const estimates = track?.estimated_cue_count ?? 0;
  const trackDescription = track
    ? [
        sourceLabels[track.provider],
        timingModel,
        track.whisper_device &&
          { cuda: "Whisper on GPU", mps: "Whisper on Apple GPU", cpu: "Whisper on CPU" }[
            track.whisper_device
          ],
        estimates > 0 && `Estimated timing on ${estimates} ${estimates === 1 ? "line" : "lines"}`,
        track.attribution,
      ]
        .filter(Boolean)
        .join(" · ")
    : "";

  async function queueLyrics() {
    const job = await requestJson<ProcessingJob>(
      lyricsUrl + "/transcribe",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          engine,
          replace,
          allow_cloud: engine === "audioshake",
          language:
            engine === "mfa"
              ? (selectedModel?.language ?? null)
              : language.trim().toLowerCase() || null,
          alignment_model: engine === "mfa" ? selectedModelId : null,
          text: aligning ? reference.trim() : null,
          attribution: aligning ? attribution || null : null,
        }),
      },
      "Could not queue the lyrics job.",
    );
    jobQueued(job);
  }

  function editCues() {
    if (!track) return;
    setDraft(editableWebVtt(track));
    setFileName("");
    setError("");
    setStatus("");
    setTab("import");
    requestAnimationFrame(() => timedText.current?.focus());
  }

  return (
    <Modal title="Lyrics and subtitles" className="lyrics-dialog" close={close}>
      <div className="lyrics-song">
        <div className="lyrics-art" aria-hidden="true">
          {recording.thumbnail_url ? (
            <img src={recording.thumbnail_url} alt="" />
          ) : (
            <Captions size={24} />
          )}
        </div>
        <div className="lyrics-song-info">
          <h3>{recording.title}</h3>
          {recording.artist && <p>{recording.artist}</p>}
        </div>
        {track && (
          <button
            type="button"
            className="btn btn-secondary btn-sm lyrics-timing-link"
            onClick={() => {
              timingPanel.current?.scrollIntoView({ block: "start" });
              timingPanel.current?.focus({ preventScroll: true });
            }}
          >
            <Timer size={15} aria-hidden="true" /> Review timing
          </button>
        )}
      </div>

      {status && (
        <p className="lyrics-feedback" role="status">
          {status}
        </p>
      )}
      {error && (
        <p className="lyrics-feedback lyrics-error" role="alert">
          {error}
        </p>
      )}
      <div className="lyrics-workspace">
        <section className="lyrics-work-area" aria-label="Lyrics editor">
          <div className="lyrics-modes" role="group" aria-label="Lyrics workflow">
            {modes.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                aria-pressed={tab === id}
                onClick={() => {
                  setTab(id);
                  setError("");
                  setStatus("");
                  setReplace(false);
                }}
              >
                <Icon size={16} aria-hidden="true" />
                {label}
              </button>
            ))}
          </div>

          {tab === "import" ? (
            <div className="lyrics-work-body">
              {recording.source_url && (
                <section className="lyrics-source-card">
                  <div>
                    <h3>YouTube captions</h3>
                    <p>Import a caption track from this recording.</p>
                  </div>
                  {youtubeTracks === null ? (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={busy}
                      onClick={() => void run(loadYouTube)}
                    >
                      Check captions
                    </button>
                  ) : youtubeTracks.length ? (
                    <div className="lyrics-inline-fields">
                      <label className="field-group">
                        Caption language
                        <select
                          className="text-input"
                          value={youtubeChoice}
                          disabled={busy}
                          onChange={(event) => setYouTubeChoice(event.target.value)}
                        >
                          {youtubeTracks.map((item) => (
                            <option key={item.id} value={item.id}>
                              {captionLabel(item)}
                            </option>
                          ))}
                        </select>
                      </label>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={busy || !youtubeChoice}
                        onClick={() => void run(importYouTube)}
                      >
                        {track ? "Replace saved subtitles" : "Import captions"}
                      </button>
                    </div>
                  ) : (
                    <p role="status">No caption tracks are available for this recording.</p>
                  )}
                </section>
              )}
              <form
                className="lyrics-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  if (!busy && draft.trim()) void run(saveDraft);
                }}
              >
                <div className="lyrics-section-heading">
                  <h3>
                    <label htmlFor="lyrics-timed-text">Timed lyrics</label>
                  </h3>
                  <label className="btn btn-secondary btn-sm lyrics-file">
                    <FileUp size={15} aria-hidden="true" /> Choose file
                    <input
                      type="file"
                      aria-label="Open LRC, SRT or WebVTT"
                      accept=".lrc,.srt,.vtt,text/plain,text/vtt"
                      disabled={busy}
                      onChange={(event) => {
                        const file = event.target.files?.[0];
                        event.target.value = "";
                        if (file) void run(() => openSubtitleFile(file));
                      }}
                    />
                  </label>
                </div>
                {fileName && <small className="lyrics-file-name">{fileName}</small>}
                <textarea
                  id="lyrics-timed-text"
                  className="text-input lyrics-text"
                  ref={timedText}
                  rows={8}
                  value={draft}
                  maxLength={300000}
                  placeholder="Paste LRC, SRT or WebVTT"
                  onChange={(event) => setDraft(event.target.value)}
                />
                <div className="lyrics-form-actions">
                  <button className="btn btn-primary" disabled={busy || !draft.trim()}>
                    {track ? "Replace timed lyrics" : "Save timed lyrics"}
                  </button>
                </div>
              </form>
            </div>
          ) : (
            <div className="lyrics-work-body">
              {aligning && (
                <LyricsLookup
                  title={recording.title}
                  artist={recording.artist}
                  lyricsUrl={lyricsUrl}
                  musixmatch={!!options?.musixmatch}
                  hasDraft={!!reference.trim()}
                  disabled={busy}
                  onUse={(text, source) => {
                    setReference(text);
                    setAttribution(source);
                    setError("");
                    setStatus("Lyrics added to the alignment draft.");
                    referenceText.current?.focus();
                  }}
                />
              )}
              <form
                className="lyrics-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  if (canQueue) void run(queueLyrics);
                }}
              >
                {aligning && (
                  <label className="field-group">
                    Lyrics in singing order
                    <textarea
                      className="text-input lyrics-text"
                      ref={referenceText}
                      rows={8}
                      maxLength={20000}
                      value={reference}
                      placeholder="Paste one line per cue. Include repeated choruses."
                      onChange={(event) => setReference(event.target.value)}
                    />
                    {attribution && <small>Source · {attribution}</small>}
                  </label>
                )}
                <div className="lyrics-inline-fields">
                  <label className="field-group">
                    Engine
                    {aligning ? (
                      <select
                        className="text-input"
                        value={aligner}
                        onChange={(event) => setAligner(event.target.value as LyricsEngine)}
                      >
                        <option value="mfa">Local lyric alignment</option>
                        <option value="audioshake">AudioShake (cloud)</option>
                      </select>
                    ) : (
                      <select
                        className="text-input"
                        value={transcriber}
                        onChange={(event) => setTranscriber(event.target.value as LyricsEngine)}
                      >
                        <option value="whisper">Faster-whisper Small</option>
                        <option value="whisper-large">Faster-whisper Large v3</option>
                        <option value="qwen">Qwen3-ASR 1.7B</option>
                        <option value="audioshake">AudioShake (cloud)</option>
                      </select>
                    )}
                  </label>
                  {engine === "mfa" ? (
                    <label className="field-group">
                      Alignment model
                      <select
                        className="text-input"
                        value={autoAlign || fastAlign ? selectedModelId : (selectedModel?.id ?? "")}
                        onChange={(event) => setAlignmentModel(event.target.value)}
                      >
                        <option value="" disabled>
                          Choose a language or accent
                        </option>
                        <option value="auto">Auto-detect by section</option>
                        <option value="fast">Fast timing (estimated)</option>
                        {models.map((model) => (
                          <option key={model.id} value={model.id}>
                            {model.label}
                            {model.installed ? " · Downloaded" : ""}
                          </option>
                        ))}
                      </select>
                    </label>
                  ) : (
                    <label className="field-group">
                      Language code
                      <input
                        className="text-input"
                        placeholder="Auto detect"
                        value={language}
                        maxLength={3}
                        pattern="[A-Za-z]{2,3}"
                        onChange={(event) => setLanguage(event.target.value)}
                      />
                    </label>
                  )}
                </div>
                {optionsError && (
                  <div className="lyrics-form-message">
                    <span>Could not check available engines.</span>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={busy}
                      onClick={() =>
                        void run(async () => {
                          setOptions(await requestJson<LyricsOptions>(optionsUrl));
                          setOptionsError(false);
                        })
                      }
                    >
                      Retry
                    </button>
                  </div>
                )}
                {options && !selectedEngineReady && (
                  <p className="lyrics-form-message">
                    {engine === "audioshake"
                      ? "Configure an AudioShake API key on the server."
                      : autoAlign
                        ? "Install Local lyric alignment and Lyric transcription in Settings → Components."
                        : fastAlign
                          ? "Install Lyric transcription in Settings → Components."
                          : "Install this engine under Settings → Components."}
                  </p>
                )}
                {!recording.vocals_path && (
                  <p className="lyrics-form-message">Prepare the vocal stem first.</p>
                )}
                {engine === "mfa" && selectedModel && !selectedModel.installed && (
                  <small>Karaoke downloads this model on first use.</small>
                )}
                {autoAlign && (
                  <small>
                    Start a new lyric line when the language changes. Karaoke downloads the required
                    models on first use and estimates timing for languages without an alignment
                    model.
                  </small>
                )}
                {fastAlign && (
                  <small>
                    Use faster-whisper to estimate word timing for your supplied lyrics. Review the
                    draft before singing.
                  </small>
                )}
                {engine === "audioshake" && (
                  <small>
                    Sending this job uploads the vocal stem and supplied lyrics and can use paid
                    credits.
                  </small>
                )}
                {engine === "qwen" && (
                  <small>Phrase timing is approximate. Review the draft before singing.</small>
                )}
                {(engine === "whisper" || engine === "whisper-large") && (
                  <small>
                    Leave the language code blank to detect language changes. Review the estimated
                    word timing before singing.
                  </small>
                )}
                {track && (
                  <label className="lyrics-replace">
                    <input
                      type="checkbox"
                      checked={replace}
                      onChange={(event) => setReplace(event.target.checked)}
                    />
                    Replace saved subtitles when the job succeeds
                  </label>
                )}
                <div className="lyrics-form-actions">
                  <button className="btn btn-primary" disabled={!canQueue}>
                    {engine === "audioshake"
                      ? "Send to AudioShake"
                      : aligning
                        ? "Align lyrics"
                        : "Queue transcription"}
                  </button>
                </div>
              </form>
            </div>
          )}
        </section>

        <aside
          className="lyrics-timing"
          aria-label="Preview and timing"
          ref={timingPanel}
          tabIndex={-1}
        >
          {track ? (
            <LyricsTiming
              track={track}
              recording={recording}
              description={trackDescription}
              exportUrl={API_URL + root + "/subtitles.vtt"}
              busy={busy}
              pauseStage={pauseStage}
              edit={editCues}
              save={(offset) => void run(() => saveTiming(offset))}
            />
          ) : (
            <div className="lyrics-empty">
              <Captions size={24} aria-hidden="true" />
              <h3>Preview &amp; timing</h3>
              <p>
                {busy
                  ? "Checking for saved subtitles…"
                  : "Saved subtitles will appear here for playback and timing checks."}
              </p>
            </div>
          )}
        </aside>
      </div>
    </Modal>
  );
}
