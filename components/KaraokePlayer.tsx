"use client";

import YouTubePreview from "./YouTubePreview";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Playback } from "../hooks/usePlayback";
import { api } from "../lib/api";
import { formatAudioSpec, formatDuration } from "../lib/format";
import type { AudioMode, Recording } from "../types";
import { MaximizeIcon, MicIcon, PauseIcon, PlayIcon, VolumeIcon, VolumeMuteIcon } from "./Icons";

type Props = {
  player: Playback;
  mini: boolean;
  onLibrary: () => void;
  onQueue: () => void;
  report: (message: string) => void;
};
const modes = { instrumental: "Karaoke", full: "Original", vocals: "Vocals" };

// Keep the next deck mounted when it becomes current. Only the instrumental
// drives transport, so a missing video or a second stem ending cannot skip a song.
function Deck({
  recording: r,
  active,
  playing,
  mode,
  volume,
  guide,
  onTime,
  onEnd,
  blocked,
  failed,
}: {
  recording: Recording;
  active: boolean;
  playing: boolean;
  mode: AudioMode;
  volume: number;
  guide: number;
  onTime: (n: number) => void;
  onEnd: () => void;
  blocked: () => void;
  failed: () => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const audioOnly = r.source_url && r.local_audio_path?.match(/\.audio\.\w+$/);
  const [video, setVideo] = useState(!!r.local_audio_path && !audioOnly);
  const [broken, setBroken] = useState(false);
  const [missing, setMissing] = useState<AudioMode[]>([]);
  const unavailable = broken || missing.includes(mode);
  // Callbacks reflect the latest queue without restarting playback on edits.
  const cb = useRef({ blocked, failed });
  useEffect(() => {
    cb.current = { blocked, failed };
  });
  useEffect(() => {
    const media = Array.from(root.current!.querySelectorAll<HTMLMediaElement>("audio,video"));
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
        if (disposed || error.name === "AbortError" || el.tagName === "VIDEO") return;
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
      mode === "instrumental" ? 1 : 0,
      mode === "full" ? 1 : 0,
      mode === "vocals" ? 1 : mode === "instrumental" ? guide : 0,
    ];
    [music, full, vocals].forEach((el, i) => {
      el.volume = volume * gains[i];
      el.muted = !volume || !gains[i];
    });
  }, [active, volume, guide, mode]);
  function sync(clock: HTMLAudioElement, force = false) {
    if (!active) return;
    onTime(clock.currentTime);
    root.current?.querySelectorAll<HTMLMediaElement>("audio,video").forEach((el) => {
      if (el === clock || el.error || !el.readyState) return;
      if (force || Math.abs(el.currentTime - clock.currentTime) > 0.1)
        el.currentTime = clock.currentTime;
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
          preload="auto"
          src={api.videoUrl(r.id)}
          poster={r.thumbnail_url ?? undefined}
          onError={() => setVideo(false)}
        />
      ) : (
        <div className="stage-artwork">
          {r.thumbnail_url ? (
            <>
              <img src={r.thumbnail_url} alt="" className="stage-artwork-blur" />
              <div className="stage-artwork-scrim" />
              <img src={r.thumbnail_url} alt="" className="stage-artwork-cover" />
            </>
          ) : (
            <div className="stage-artwork-fallback">
              <div className="stage-glyph">
                <MicIcon size={38} />
              </div>
              <strong>{r.title}</strong>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function KaraokePlayer({ player: p, mini, onLibrary, onQueue, report }: Props) {
  const root = useRef<HTMLDivElement>(null);
  const [mode, setMode] = useState<AudioMode>("instrumental");
  const [volume, setVolume] = useState(0.9);
  const [guide, setGuide] = useState(0);
  const [muted, setMuted] = useState(false);
  const [time, setTime] = useState(0);
  const tv = useRef<Window | null>(null);
  const r = p.recording;
  const singer = p.session.current?.singer;
  const next = p.session.queue.find((e) => p.find(e));
  const duration = r?.duration ?? 0;
  useEffect(() => {
    setTime(0);
  }, [p.turn]);
  function fullscreen() {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void root.current?.requestFullscreen?.().catch(() => report("Fullscreen unavailable."));
  }
  function openTV() {
    const w = window.open("", "karaoke-stage", "popup,width=1000,height=640");
    if (!w) {
      report("Allow pop-ups for the TV display.");
      return;
    }
    tv.current = w;
    const doc = w.document;
    doc.title = "AIO Karaoke · Stage";
    doc.body.style.cssText =
      "margin:0;background:#08090c;color:white;text-align:center;font:600 2.8vw system-ui;display:grid;align-content:center;height:100vh";
    const video = doc.createElement("video");
    video.muted = true;
    video.playsInline = true;
    video.style.cssText = "width:100%;height:78vh;object-fit:contain";
    const title = doc.createElement("div"),
      subtitle = doc.createElement("div");
    subtitle.style.cssText = "color:#b8f35a;font-size:2vw";
    doc.body.replaceChildren(video, title, subtitle);
    doc.body.ondblclick = () =>
      doc.fullscreenElement ? doc.exitFullscreen() : doc.body.requestFullscreen();
    w.focus();
  }
  useEffect(
    () => () => {
      tv.current?.close();
    },
    [],
  );
  useEffect(() => {
    if (!r) {
      tv.current?.close();
      return;
    }
    const timer = setInterval(() => {
      const w = tv.current;
      if (!w || w.closed) return;
      const doc = w.document;
      const mirror = doc.querySelector("video");
      if (!mirror) return;
      const original = root.current?.querySelector<HTMLVideoElement>('[data-active="true"] video');
      mirror.hidden = !original;
      if (original) {
        if (mirror.src !== original.src) mirror.src = original.src;
        if (mirror.readyState && Math.abs(mirror.currentTime - original.currentTime) > 0.16)
          mirror.currentTime = original.currentTime;
        if (original.paused) mirror.pause();
        else if (mirror.paused) void mirror.play().catch(() => {});
      } else if (!mirror.paused) mirror.pause();
      doc.body.children[1].textContent = [singer, r.title].filter(Boolean).join(" · ");
      doc.body.children[2].textContent = p.delay
        ? "Starting in " + p.delay
        : p.next
          ? "Up next · " + [next?.singer, p.next.title].filter(Boolean).join(" · ")
          : "";
    }, 250);
    return () => clearInterval(timer);
  }, [r, singer, p.next, p.delay, next]);
  useEffect(() => {
    if (!r) return;
    function keys(e: KeyboardEvent) {
      if (
        e.metaKey ||
        e.ctrlKey ||
        e.altKey ||
        e.repeat ||
        (e.target as HTMLElement)?.closest("dialog,input,textarea,select,button,[contenteditable]")
      )
        return;
      if (e.code === "Space") {
        e.preventDefault();
        p.toggle();
      }
      if (e.key.toLowerCase() === "f") fullscreen();
      if (e.key.toLowerCase() === "m") setMode((m) => (m === "full" ? "instrumental" : "full"));
    }
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  });
  if (!r) return null;
  return (
    <div ref={root} className={"studio-player" + (mini ? " mini" : "")}>
      <div className="stage-viewport" onClick={p.toggle}>
        {[r, p.next].map(
          (song, i) =>
            song && (
              <Deck
                key={[p.turn + i, song.id].join("-")}
                recording={song}
                active={!i}
                playing={p.playing}
                mode={mode}
                volume={muted ? 0 : volume}
                guide={guide}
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
        <div className="stage-top-overlay">
          <span className="pill pill-stage">
            {p.delay ? "Starting in " + p.delay : modes[mode]}
          </span>
        </div>
      </div>
      <div className="stage-controls">
        <div className="stage-meta-row">
          <button className="stage-track-info title-link" onClick={onLibrary}>
            <h2>{r.title}</h2>
            <p>{[singer, r.artist, formatAudioSpec(r)].filter(Boolean).join(" · ")}</p>
          </button>
          <button className="btn btn-secondary btn-sm upcoming" onClick={onQueue}>
            {p.delay
              ? "Starting in " + p.delay
              : p.next
                ? "Next · " + [next?.singer, p.next.title].filter(Boolean).join(" · ")
                : "Up next"}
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
            aria-label="Seek position"
            style={
              { "--fill": (duration ? (time / duration) * 100 : 0) + "%" } as React.CSSProperties
            }
            onChange={(e) => {
              const target = Number(e.target.value);
              setTime(target);
              root.current
                ?.querySelectorAll<HTMLMediaElement>(
                  '[data-active="true"] audio,[data-active="true"] video',
                )
                .forEach((el) => {
                  if (el.readyState) el.currentTime = target;
                });
            }}
          />
          <span className="timecode mono">{formatDuration(duration)}</span>
        </div>
        <div className="transport-row">
          <div className="transport-left">
            <button
              className="icon-btn"
              aria-label="Previous song"
              disabled={!p.session.history.length}
              onClick={p.previous}
            >
              |◀
            </button>
            <button
              className="play-button"
              aria-label={p.playing ? "Pause playback" : "Start playback"}
              onClick={p.toggle}
            >
              {p.playing ? <PauseIcon size={18} /> : <PlayIcon size={18} />}
            </button>
            <button
              className="icon-btn"
              aria-label="Next song"
              disabled={!p.next}
              onClick={() => p.advance()}
            >
              ▶|
            </button>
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
          </div>
          <div className="transport-right">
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
            <button className="icon-btn" aria-label="Fullscreen" onClick={fullscreen}>
              <MaximizeIcon size={16} />
            </button>
          </div>
        </div>
        <div className="row-tools stage-extras">
          {mode === "instrumental" && (
            <label>
              Guide {Math.round(guide * 100)}%{" "}
              <input
                aria-label="Guide vocal level"
                type="range"
                min="0"
                max="1"
                step=".01"
                value={guide}
                onChange={(e) => setGuide(+e.target.value)}
              />
            </label>
          )}
          <YouTubePreview url={r.source_url} title={r.title} pause={p.pause} />
          <button className="btn btn-secondary btn-sm" onClick={openTV}>
            TV display ↗
          </button>
        </div>
      </div>
    </div>
  );
}
