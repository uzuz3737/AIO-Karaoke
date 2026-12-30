"use client";

import {
  Music2,
  SkipBack,
  SkipForward,
  SlidersHorizontal,
  Tv,
  Expand,
  ChevronDown,
  Captions,
} from "lucide-react";
import Modal from "./Modal";
import YouTubePreview from "./YouTubePreview";

import { createPortal } from "react-dom";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Playback } from "../hooks/usePlayback";
import { api, requestJson } from "../lib/api";
import { subtitleAt, type LyricsTrack } from "../lib/lyrics";
import { formatAudioSpec, formatDuration } from "../lib/format";
import type { AudioMode, Recording } from "../types";
import { MaximizeIcon, PauseIcon, PlayIcon, VolumeIcon, VolumeMuteIcon } from "./Icons";

import {
  handleStageKey,
  StageArtwork,
  StageCaption,
  toggleFullscreen,
  TvStage,
  useStageDisplay,
} from "./StageDisplay";

type Props = {
  player: Playback;
  mini: boolean;
  onToggleStage: () => void;
  onQueue: () => void;
  editLyrics: (recording: Recording) => void;
  lyricsRevision: number;
  report: (message: string) => void;
};
const modes = { instrumental: "Karaoke", full: "Original", vocals: "Vocals" };

// Keep the next deck mounted when it becomes current. Only the instrumental
// drives transport, so a missing video or a second stem ending cannot skip a song.
function Deck({
  recording: r,
  active,
  playing,
  showVideo,
  mode,
  volume,
  guide,
  backing,
  offset,
  onTime,
  onEnd,
  blocked,
  failed,
}: {
  recording: Recording;
  active: boolean;
  playing: boolean;
  showVideo: boolean;
  mode: AudioMode;
  volume: number;
  guide: number;
  backing: number;
  offset: number;
  onTime: (n: number) => void;
  onEnd: () => void;
  blocked: () => void;
  failed: () => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const audioOnly = r.source_url && r.local_audio_path?.match(/\.audio\.\w+$/);
  const [failedVideoPath, setFailedVideoPath] = useState<string | null>(null);
  const video = !!r.local_audio_path && !audioOnly && failedVideoPath !== r.local_audio_path;
  const [broken, setBroken] = useState(false);
  const [missing, setMissing] = useState<AudioMode[]>([]);
  const unavailable = broken || missing.includes(mode);
  // Callbacks reflect the latest queue without restarting playback on edits.
  const cb = useRef({ blocked, failed });
  useEffect(() => {
    cb.current = { blocked, failed };
  });
  useEffect(() => {
    const media = Array.from(root.current!.querySelectorAll<HTMLMediaElement>("audio"));
    const clock = media[0];
    if (!active || !playing) return;
    if (unavailable) {
      cb.current.failed();
      return;
    }
    let disposed = false;
    if (clock.ended) for (const el of media) el.currentTime = 0;
    for (const el of media) {
      if (el.error) continue;
      void el.play().catch((error) => {
        if (disposed || error.name === "AbortError") return;
        if (error.name === "NotAllowedError") cb.current.blocked();
        else if (el === clock) setBroken(true);
      });
    }
    return () => {
      disposed = true;
      for (const el of media) el.pause();
    };
  }, [active, playing, unavailable]);
  useLayoutEffect(() => {
    if (!active) return;
    const [music, full, vocals] = root.current!.querySelectorAll("audio");
    const gains = [
      mode === "instrumental" ? backing : 0,
      mode === "full" ? 1 : 0,
      mode === "vocals" ? 1 : mode === "instrumental" ? guide : 0,
    ];
    [music, full, vocals].forEach((el, i) => {
      el.volume = volume * gains[i];
      el.muted = !volume || !gains[i];
    });
  }, [active, volume, guide, mode, backing]);
  useEffect(() => {
    if (!active) return;
    const v = root.current?.querySelector("video"),
      clock = root.current?.querySelector("audio");
    if (!v || !clock) return;
    if (showVideo && v.readyState) sync(clock, true);
    else v.pause();
  }, [active, offset, showVideo, playing]);
  function sync(clock: HTMLAudioElement, force = false) {
    if (!active) return;
    onTime(clock.currentTime);
    root.current?.querySelectorAll<HTMLMediaElement>("audio,video").forEach((el) => {
      if (el === clock || el.error || !el.readyState) return;
      const isVideo = el.tagName === "VIDEO";
      if (isVideo && !showVideo) return;
      const target = clock.currentTime + (isVideo ? offset / 1000 : 0);
      if (target < 0) {
        el.pause();
        if (el.currentTime) el.currentTime = 0;
        return;
      }
      if (force || Math.abs(el.currentTime - target) > (isVideo ? 0.35 : 0.1)) el.currentTime = target;
      if (clock.paused) el.pause();
      if (!clock.paused && !el.ended && el.paused) void el.play().catch(() => {});
    });
  }
  function hold() {
    if (active)
      root.current
        ?.querySelectorAll<HTMLMediaElement>("audio:not(:first-child),video")
        .forEach((el) => el.pause());
  }
  return (
    <div ref={root} hidden={!active} data-active={active} className="deck">
      <audio
        src={api.audioUrl(r.id, "instrumental")}
        preload="auto"
        onTimeUpdate={(e) => sync(e.currentTarget)}
        onSeeked={(e) => sync(e.currentTarget, true)}
        onWaiting={hold}
        onPlaying={(e) => sync(e.currentTarget)}
        onError={() => setBroken(true)}
        onEnded={() => {
          if (active && playing) onEnd();
        }}
      />
      <audio
        src={api.audioUrl(r.id, "normalized")}
        preload={active ? "auto" : "metadata"}
        onError={() => setMissing((list) => [...list, "full"])}
      />
      <audio
        src={api.audioUrl(r.id, "vocals")}
        preload={active ? "auto" : "metadata"}
        onError={() => setMissing((list) => [...list, "vocals"])}
      />
      {video ? (
        <video
          muted
          playsInline
          className="stage-video"
          preload={showVideo ? "auto" : "metadata"}
          src={api.videoUrl(r.id)}
          poster={r.thumbnail_url ?? undefined}
          onLoadedData={() => {
            const clock = root.current?.querySelector("audio");
            if (clock) sync(clock, true);
          }}
          onError={() => setFailedVideoPath(r.local_audio_path)}
        />
      ) : (
        <StageArtwork recording={r} />
      )}
    </div>
  );
}

export default function KaraokePlayer({
  player: p,
  mini,
  onToggleStage,
  onQueue,
  editLyrics,
  lyricsRevision,
  report,
}: Props) {
  const root = useRef<HTMLDivElement>(null);
  const [mode, setMode] = useState<AudioMode>("instrumental");
  const [volume, setVolume] = useState(0.9);
  const [guide, setGuide] = useState(0);
  const [backing, setBacking] = useState(1);
  const [offset, setOffset] = useState(0);
  const [mix, setMix] = useState(false);
  const { full, controlsVisible, revealControls } = useStageDisplay(root);
  const [muted, setMuted] = useState(false);
  const [time, setTime] = useState(0);
  const [captions, setCaptions] = useState(true);
  const [lyrics, setLyrics] = useState<{ recordingId: number; track: LyricsTrack } | null>(null);
  const [tv, setTv] = useState<Window | null>(null);
  const tvRef = useRef<Window | null>(null);
  const r = p.recording;
  const singer = p.session.current?.singer;
  const next = p.session.queue.find((e) => p.find(e));
  const duration = r?.duration ?? 0;
  const recordingId = r?.id;
  const hasLyrics = !!lyrics && lyrics.recordingId === recordingId;
  const caption = captions && hasLyrics && !p.delay ? subtitleAt(lyrics.track, time) : "";
  useEffect(() => {
    if (!recordingId) return;
    const controller = new AbortController();
    requestJson<LyricsTrack | null>("/api/recordings/" + recordingId + "/lyrics", {
      signal: controller.signal,
    })
      .then((track) => {
        if (!controller.signal.aborted) setLyrics(track ? { recordingId, track } : null);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [recordingId, lyricsRevision]);
  const sourceVideo = useCallback(
    () => root.current?.querySelector<HTMLVideoElement>('[data-active="true"] video'),
    [],
  );
  const sourceClock = useCallback(
    () => root.current?.querySelector<HTMLAudioElement>('[data-active="true"] audio'),
    [],
  );

  useEffect(() => {
    setTime(0);
  }, [p.turn]);

  function fullscreen() {
    void toggleFullscreen(root.current, report);
  }
  function toggleCaptions() {
    setCaptions((enabled) => !enabled);
  }
  function switchMix() {
    setMode((current) => (current === "full" ? "instrumental" : "full"));
  }
  function openTV() {
    if (tvRef.current && !tvRef.current.closed) {
      tvRef.current.focus();
      return;
    }
    const url = new URL("/tv.html", location.origin);
    const popup = window.open(url, "karaoke-stage", "popup,width=1000,height=640");
    if (!popup) {
      report("Allow pop-ups for the TV display.");
      return;
    }
    tvRef.current = popup;
    popup.focus();
    const deadline = Date.now() + 6500;
    const ready = window.setInterval(() => {
      if (popup.closed || tvRef.current !== popup) {
        window.clearInterval(ready);
        return;
      }
      if (Date.now() > deadline) {
        window.clearInterval(ready);
        report("The TV display could not load.");
        popup.close();
        return;
      }
      // Wait for the same-origin document before mounting the portal.
      let doc: Document;
      try {
        doc = popup.document;
        if (doc.URL !== url.href || !doc.body) return;
      } catch {
        return;
      }
      window.clearInterval(ready);
      const style = doc.createElement("style");
      style.textContent = Array.from(document.styleSheets)
        .filter((sheet) => !sheet.href || new URL(sheet.href).origin === location.origin)
        .flatMap((sheet) => Array.from(sheet.cssRules, (rule) => rule.cssText))
        .join("\n");
      doc.head.append(style);
      popup.addEventListener(
        "pagehide",
        () => {
          if (tvRef.current === popup) {
            tvRef.current = null;
            setTv(null);
          }
        },
        { once: true },
      );
      setTv(popup);
    }, 40);
  }

  useEffect(() => {
    const closeTV = () => tvRef.current?.close();
    window.addEventListener("pagehide", closeTV);
    return () => {
      window.removeEventListener("pagehide", closeTV);
      closeTV();
    };
  }, []);
  useEffect(() => {
    if (!r) return;
    function keys(event: KeyboardEvent) {
      if (document.querySelector("dialog[open]")) return;
      handleStageKey(event, { toggle: p.toggle, fullscreen, switchMix, toggleCaptions });
    }
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  });
  const compact = mini && !full;
  const switcher = (
    <div className="stem-switcher">
      {(Object.keys(modes) as AudioMode[]).map((key) => (
        <button
          key={key}
          className={"stem-pill" + (mode === key ? " active" : "")}
          aria-pressed={mode === key}
          onClick={() => setMode(key)}
        >
          {modes[key]}
        </button>
      ))}
    </div>
  );
  const tvDisplay =
    tv &&
    !tv.closed &&
    createPortal(
      <TvStage
        win={tv}
        recording={r}
        sourceVideo={sourceVideo}
        sourceClock={sourceClock}
        clockKey={p.turn}
        offset={offset}
        shortcuts={{ toggle: p.toggle, switchMix, toggleCaptions }}
        caption={caption}
        captionsEnabled={captions}
        hasLyrics={hasLyrics}
        playing={p.playing}
        currentTitle={r ? [singer, r.title].filter(Boolean).join(" · ") : "Waiting for a song"}
        nextTitle={
          p.delay
            ? "Starting in " + p.delay
            : p.next
              ? "Up next · " + [next?.singer, p.next.title].filter(Boolean).join(" · ")
              : ""
        }
        mixLabel={modes[mode]}
        previous={p.session.history.length ? p.previous : undefined}
        next={p.next ? () => p.advance() : undefined}
        report={report}
      />,
      tv.document.body,
    );
  return (
    <div
      ref={root}
      className={"studio-player" + (compact ? " mini" : "")}
      tabIndex={-1}
      data-controls-hidden={!controlsVisible}
      onPointerMove={(event) => {
        if (full && (event.target as Node).ownerDocument === document) revealControls();
      }}
      onPointerDown={(event) => {
        if (
          full &&
          event.pointerType === "touch" &&
          (event.target as Node).ownerDocument === document
        )
          revealControls();
      }}
    >
      {r && (
        <div className="stage-viewport" onClick={p.toggle}>
          {[r, p.next].map(
            (song, i) =>
              song && (
                <Deck
                  key={[p.turn + i, song.id].join("-")}
                  recording={song}
                  active={!i}
                  playing={p.playing}
                  showVideo={!compact && !i}
                  mode={mode}
                  volume={muted ? 0 : volume}
                  guide={guide}
                  backing={backing}
                  offset={offset}
                  onTime={setTime}
                  onEnd={() => p.advance("ended")}
                  failed={() => {
                    report("Cannot play " + song.title + ". Check the selected stem.");
                    p.advance("error");
                  }}
                  blocked={() => {
                    p.pause();
                    report("Press play to allow playback in this browser.");
                  }}
                />
              ),
          )}
          <StageCaption text={caption} />
          <div className="stage-top-overlay">
            <span className="pill pill-stage">
              {p.delay ? "Starting in " + p.delay : modes[mode]}
            </span>
          </div>
        </div>
      )}
      {!compact && r && (
        <div className="stage-actions row-tools">
          {switcher}
          <button className="btn btn-secondary btn-sm" onClick={full ? fullscreen : onToggleStage}>
            <ChevronDown size={16} />
            {full ? "Exit fullscreen" : "Minimize"}
          </button>
          <button
            className="btn btn-secondary btn-sm upcoming"
            onClick={() => {
              if (full) fullscreen();
              onQueue();
            }}
          >
            {p.next
              ? "Next · " + [next?.singer, p.next.title].filter(Boolean).join(" · ")
              : "Up next"}
          </button>
          <button className="btn btn-secondary btn-sm" onClick={() => editLyrics(r)}>
            Lyrics
          </button>
          {hasLyrics && (
            <button
              className="icon-btn"
              aria-label="Subtitles"
              title="Subtitles (C)"
              aria-pressed={captions}
              onClick={toggleCaptions}
            >
              <Captions size={18} />
            </button>
          )}
          <YouTubePreview url={r.source_url} title={r.title} pause={p.pause} />
          <button className="btn btn-secondary btn-sm" onClick={openTV}>
            <Tv size={15} />
            TV display
          </button>
          {!full && (
            <button className="icon-btn" aria-label="Fullscreen" onClick={fullscreen}>
              <MaximizeIcon size={18} />
            </button>
          )}
        </div>
      )}
      <div className="bar">
        <button
          className="playing-info"
          disabled={!r}
          onClick={full ? fullscreen : onToggleStage}
          title={full ? "Exit fullscreen" : compact ? "Open stage" : "Minimize"}
        >
          <span className="cover">
            {r?.thumbnail_url ? <img src={r.thumbnail_url} alt="" /> : <Music2 size={22} />}
          </span>
          <span className="song-copy">
            <strong>{r?.title ?? "No song selected"}</strong>
            <span>
              {p.delay
                ? "Starting in " + p.delay
                : r
                  ? [singer, r.artist || modes[mode]].filter(Boolean).join(" · ")
                  : "Choose a song to begin"}
            </span>
          </span>
        </button>
        <div className="transport">
          <div className="buttons">
            <button
              className="icon-btn"
              aria-label="Previous song"
              disabled={!p.session.history.length}
              onClick={p.previous}
            >
              <SkipBack fill="currentColor" size={17} />
            </button>
            <button
              className="play-button"
              disabled={!r && !p.next}
              aria-label={p.playing ? "Pause playback" : "Start playback"}
              onClick={() => (r ? p.toggle() : p.advance())}
            >
              {p.playing ? <PauseIcon size={18} /> : <PlayIcon size={18} />}
            </button>
            <button
              className="icon-btn"
              aria-label="Next song"
              disabled={!p.next}
              onClick={() => p.advance()}
            >
              <SkipForward fill="currentColor" size={17} />
            </button>
          </div>
          <div className="scrubber-row">
            <span className="timecode mono">{formatDuration(time)}</span>
            <input
              type="range"
              className="scrubber"
              min={0}
              max={duration}
              value={Math.min(time, duration)}
              step=".1"
              disabled={!duration}
              aria-label="Seek position"
              style={
                {
                  "--fill": (duration ? (time / duration) * 100 : 0) + "%",
                } as React.CSSProperties
              }
              onChange={(e) => {
                const target = Number(e.target.value);
                setTime(target);
                root.current
                  ?.querySelectorAll<HTMLMediaElement>(
                    '[data-active="true"] audio,[data-active="true"] video',
                  )
                  .forEach((el) => {
                    if (el.readyState)
                      el.currentTime = Math.max(
                        0,
                        target + (el.tagName === "VIDEO" ? offset / 1000 : 0),
                      );
                  });
              }}
            />
            <span className="timecode mono">{formatDuration(duration)}</span>
          </div>
        </div>
        <div className="bar-tools">
          <div className="volume-control">
            <button
              className="icon-btn"
              aria-label={muted ? "Unmute" : "Mute"}
              onClick={() => setMuted(!muted)}
            >
              {muted ? <VolumeMuteIcon size={16} /> : <VolumeIcon size={16} />}
            </button>
            <input
              className="volume-slider"
              type="range"
              min="0"
              max="1"
              step=".01"
              aria-label="Volume"
              value={muted ? 0 : volume}
              style={{ "--fill": (muted ? 0 : volume * 100) + "%" } as React.CSSProperties}
              onChange={(e) => {
                setVolume(+e.target.value);
                setMuted(false);
              }}
            />
          </div>

          <button
            className="icon-btn"
            title="Mixer"
            aria-label="Mixer"
            onClick={() => setMix(true)}
          >
            <SlidersHorizontal size={19} />
          </button>
          {compact && (
            <button
              className="icon-btn stage-open"
              title="Open stage"
              aria-label="Open stage"
              disabled={!r}
              onClick={onToggleStage}
            >
              <Expand size={18} />
            </button>
          )}
        </div>
      </div>
      {mix && (
        <Modal title="Mixer" close={() => setMix(false)}>
          <div className="mix">
            {switcher}
            <label>
              Volume · {muted ? 0 : Math.round(volume * 100)}%
              <input
                type="range"
                max={100}
                value={muted ? 0 : volume * 100}
                onChange={(e) => {
                  setMuted(false);
                  setVolume(+e.target.value / 100);
                }}
              />
            </label>
            {mode === "instrumental" && (
              <>
                <label>
                  Instrumental · {Math.round(backing * 100)}%
                  <input
                    type="range"
                    aria-label="Instrumental level"
                    max={100}
                    value={backing * 100}
                    onChange={(e) => setBacking(+e.target.value / 100)}
                  />
                </label>
                <label>
                  Guide vocals · {Math.round(guide * 100)}%
                  <input
                    type="range"
                    aria-label="Guide vocal level"
                    max={100}
                    value={guide * 100}
                    onChange={(e) => setGuide(+e.target.value / 100)}
                  />
                </label>
              </>
            )}
            <label>
              Local video offset · {offset} ms
              <input
                type="range"
                min={-1500}
                max={1500}
                step={25}
                value={offset}
                onChange={(e) => setOffset(+e.target.value)}
              />
            </label>
            <small>Positive values advance the video. {r && formatAudioSpec(r)}</small>
            <button
              className="btn btn-secondary"
              onClick={() => {
                setOffset(0);
                setVolume(0.9);
                setMuted(false);
                setMode("instrumental");
                setGuide(0);
                setBacking(1);
              }}
            >
              Reset mix
            </button>
          </div>
        </Modal>
      )}
      {tvDisplay}
    </div>
  );
}
