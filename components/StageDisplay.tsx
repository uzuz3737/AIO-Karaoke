import { memo, useEffect, useRef, useState, type CSSProperties, type RefObject } from "react";
import { Captions, Expand, Minimize, SkipBack, SkipForward } from "lucide-react";
import type { Recording } from "../types";
import { cueIndexAt, wordFill, wordIndexAt, type Cue, type LyricsTrack } from "../lib/lyrics";
import { MicIcon, PauseIcon, PlayIcon } from "./Icons";
import KaraokeWords from "./KaraokeWords";

type CaptionFrame = {
  track: LyricsTrack;
  cue?: Cue;
  wordIndex: number;
  singing: boolean;
  fill: string;
};

export const StageCaption = memo(function StageCaption({
  track,
  sourceClock,
  clockKey,
  displayWindow,
}: {
  track: LyricsTrack | null;
  sourceClock: () => HTMLAudioElement | null | undefined;
  clockKey: number;
  displayWindow?: Window;
}) {
  const [frame, setFrame] = useState<CaptionFrame | null>(null);
  const captionLine = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const clock = sourceClock();
    if (!clock || !track) return;
    const view = displayWindow ?? window;
    const precise = track.cues.some((cue) => cue.words?.length);
    let previous: CaptionFrame | undefined;
    let tick: number | undefined;

    function sample() {
      if (!clock || !track) return;
      const time = clock.currentTime * 1000 - track.offset_ms;
      const cue = track.cues[cueIndexAt(track.cues, time)];
      const wordIndex = wordIndexAt(cue, time);
      const word = cue?.words?.[wordIndex];
      const singing = !!word && time < word.end_ms;
      const fill = wordFill(word, time);
      if (singing || previous?.singing) captionLine.current?.style.setProperty("--karaoke-fill", fill);
      if (previous?.cue === cue && previous?.wordIndex === wordIndex && previous.singing === singing)
        return;
      previous = { track, cue, wordIndex, singing, fill };
      setFrame(previous);
    }

    function animate() {
      tick = undefined;
      refresh();
    }

    function refresh() {
      sample();
      if (precise && clock && !clock.paused && !clock.ended) {
        tick ??= view.requestAnimationFrame(animate);
      } else if (tick !== undefined) {
        view.cancelAnimationFrame(tick);
        tick = undefined;
      }
    }

    const events = ["timeupdate", "seeking", "seeked", "playing", "pause", "ended", "loadedmetadata"];
    events.forEach((event) => clock.addEventListener(event, refresh));
    refresh();
    return () => {
      events.forEach((event) => clock.removeEventListener(event, refresh));
      if (tick !== undefined) view.cancelAnimationFrame(tick);
    };
  }, [clockKey, displayWindow, sourceClock, track]);

  return frame?.track === track && frame.cue ? (
    <div className="stage-caption">
      <span
        className="stage-caption-line"
        dir="auto"
        ref={captionLine}
        style={{ "--karaoke-fill": frame.fill } as CSSProperties}
      >
        <KaraokeWords cue={frame.cue} wordIndex={frame.wordIndex} singing={frame.singing} />
      </span>
    </div>
  ) : null;
});

export function StageArtwork({ recording }: { recording: Recording }) {
  return (
    <div className="stage-artwork">
      {recording.thumbnail_url ? (
        <>
          <img src={recording.thumbnail_url} alt="" className="stage-artwork-blur" />
          <div className="stage-artwork-scrim" />
          <img src={recording.thumbnail_url} alt="" className="stage-artwork-cover" />
        </>
      ) : (
        <div className="stage-artwork-fallback">
          <div className="stage-glyph">
            <MicIcon size={38} />
          </div>
          <strong>{recording.title}</strong>
        </div>
      )}
    </div>
  );
}

export function useStageDisplay(root: RefObject<HTMLDivElement | null>) {
  const [full, setFull] = useState(false);
  const [controlsVisible, setControlsVisible] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => {
    const display = root.current;
    if (!display) return;
    const doc = display.ownerDocument;
    function changed() {
      const entered = doc.fullscreenElement === display;
      setFull(entered);
      clearTimeout(timer.current);
      setControlsVisible(false);
      if (entered) display?.focus({ preventScroll: true });
    }
    doc.addEventListener("fullscreenchange", changed);
    return () => {
      doc.removeEventListener("fullscreenchange", changed);
      clearTimeout(timer.current);
    };
  }, [root]);

  function revealControls() {
    setControlsVisible(true);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      const display = root.current;
      const focused = display?.ownerDocument.activeElement;
      if (
        display &&
        focused &&
        display.contains(focused) &&
        !focused.matches(":focus-visible") &&
        !focused.closest("dialog")
      ) {
        display.focus({ preventScroll: true });
      }
      setControlsVisible(false);
    }, 2200);
  }

  return { full, controlsVisible, revealControls };
}

export async function toggleFullscreen(
  element: HTMLElement | null,
  report: (message: string) => void,
) {
  if (!element) return;
  const doc = element.ownerDocument;
  try {
    if (doc.fullscreenElement === element) await doc.exitFullscreen();
    else if (element.requestFullscreen) await element.requestFullscreen();
    else report("Fullscreen is unavailable in this browser.");
  } catch {
    report("Fullscreen could not start in this window.");
  }
}

export type StageShortcuts = {
  toggle: () => void;
  fullscreen: () => void;
  switchMix: () => void;
  toggleCaptions?: () => void;
};

export function handleStageKey(event: KeyboardEvent, actions: StageShortcuts) {
  const target = event.target as HTMLElement | null;
  if (
    event.defaultPrevented ||
    event.metaKey ||
    event.ctrlKey ||
    event.altKey ||
    event.repeat ||
    target?.closest?.("dialog,input,textarea,select,[contenteditable]")
  )
    return;
  if (event.code === "Space" && !target?.closest?.("button,a[href],summary")) {
    event.preventDefault();
    actions.toggle();
  } else if (event.key.toLowerCase() === "f") {
    event.preventDefault();
    actions.fullscreen();
  } else if (event.key.toLowerCase() === "m") {
    event.preventDefault();
    actions.switchMix();
  } else if (event.key.toLowerCase() === "c" && actions.toggleCaptions) {
    event.preventDefault();
    actions.toggleCaptions();
  }
}

type TvProps = {
  win: Window;
  recording: Recording | undefined;
  sourceVideo: () => HTMLVideoElement | null | undefined;
  sourceClock: () => HTMLAudioElement | null | undefined;
  clockKey: number;
  offset: number;
  shortcuts: Omit<StageShortcuts, "fullscreen">;
  playing: boolean;
  currentTitle: string;
  nextTitle: string;
  mixLabel: string;
  lyrics: LyricsTrack | null;
  captionsEnabled: boolean;
  hasLyrics: boolean;
  previous?: () => void;
  next?: () => void;
  report: (message: string) => void;
};

export function TvStage({
  win,
  recording,
  sourceVideo,
  sourceClock,
  clockKey,
  offset,
  shortcuts,
  playing,
  currentTitle,
  nextTitle,
  mixLabel,
  lyrics,
  captionsEnabled,
  hasLyrics,
  previous,
  next,
  report,
}: TvProps) {
  const root = useRef<HTMLDivElement>(null);
  const mirror = useRef<HTMLVideoElement>(null);
  const [showVideo, setShowVideo] = useState(false);
  const lastSeek = useRef(-Infinity);
  const playPending = useRef(false);
  const controls = useRef({ shortcuts, report });
  controls.current = { shortcuts, report };
  const { full, controlsVisible, revealControls } = useStageDisplay(root);
  const fullscreen = () => void toggleFullscreen(root.current, report);

  useEffect(() => {
    const clock = sourceClock();
    let buffering = false;
    function sync(force = false) {
      if (win.closed || !mirror.current) return;
      const video = mirror.current;
      const original = sourceVideo();
      const url = original?.src;
      if (!clock || !url) {
        setShowVideo(false);
        video.pause();
        if (video.hasAttribute("src")) {
          video.removeAttribute("src");
          video.load();
        }
        return;
      }
      if (video.getAttribute("src") !== url) {
        setShowVideo(false);
        video.src = url;
        lastSeek.current = -Infinity;
      }
      if (video.error || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return;
      setShowVideo(true);
      const target = clock.currentTime + offset / 1000;
      const drift = target - video.currentTime;
      const now = performance.now();
      if (force || (!video.seeking && Math.abs(drift) > 0.65 && now - lastSeek.current > 900)) {
        video.currentTime = Math.max(0, target);
        lastSeek.current = now;
      }
      video.playbackRate = Math.abs(drift) < 0.10 ? 1 : Math.min(1.06, Math.max(0.94, 1 + drift / 5));
      if (clock.paused || buffering || target < 0) video.pause();
      else if (video.paused && !video.ended && !playPending.current) {
        playPending.current = true;
        void video.play().catch(() => {}).finally(() => { playPending.current = false; });
      }
    }
    const seek = () => sync(true);
    const refresh = () => sync();
    const wait = () => { buffering = true; sync(); };
    const resume = () => { buffering = false; sync(); };
    const video = mirror.current;
    clock?.addEventListener("seeked", seek);
    video?.addEventListener("loadeddata", seek);
    clock?.addEventListener("pause", refresh);
    clock?.addEventListener("waiting", wait);
    clock?.addEventListener("playing", resume);
    sync(true);
    const timer = win.setInterval(refresh, 300);
    return () => {
      win.clearInterval(timer);
      clock?.removeEventListener("seeked", seek);
      video?.removeEventListener("loadeddata", seek);
      clock?.removeEventListener("pause", refresh);
      clock?.removeEventListener("waiting", wait);
      clock?.removeEventListener("playing", resume);
    };
  }, [sourceVideo, sourceClock, recording?.id, clockKey, offset, win]);

  useEffect(() => {
    const keys = (event: KeyboardEvent) =>
      handleStageKey(event, {
        ...controls.current.shortcuts,
        fullscreen: () => void toggleFullscreen(root.current, controls.current.report),
      });
    win.addEventListener("keydown", keys);
    return () => win.removeEventListener("keydown", keys);
  }, [win]);

  return (
    <div
      className="tv-stage"
      aria-label="TV stage"
      ref={root}
      tabIndex={-1}
      data-controls-hidden={!controlsVisible}
      onPointerMove={revealControls}
      onPointerDown={(e) => {
        if (e.pointerType === "touch") revealControls();
      }}
      onDoubleClick={(e) => {
        if (!(e.target as HTMLElement).closest(".tv-overlay")) fullscreen();
      }}
    >
      <video
        ref={mirror}
        className="stage-video"
        muted
        playsInline
        preload="auto"
        hidden={!showVideo}
        onError={() => setShowVideo(false)}
      />
      {!showVideo && recording && <StageArtwork recording={recording} />}
      <StageCaption track={lyrics} sourceClock={sourceClock} clockKey={clockKey} displayWindow={win} />
      <div className="tv-overlay">
        <div className="song-copy">
          <strong>{currentTitle}</strong>
          {nextTitle && <span>{nextTitle}</span>}
        </div>
        <div className="row-tools" role="group" aria-label="TV playback">
          <button
            className="icon-btn"
            aria-label="Previous song"
            disabled={!previous}
            onClick={previous}
          >
            <SkipBack size={17} aria-hidden="true" />
          </button>
          <button
            className="play-button"
            aria-label={playing ? "Pause playback" : "Start playback"}
            onClick={shortcuts.toggle}
          >
            {playing ? <PauseIcon size={18} /> : <PlayIcon size={18} />}
          </button>
          <button className="icon-btn" aria-label="Next song" disabled={!next} onClick={next}>
            <SkipForward size={17} aria-hidden="true" />
          </button>
          <button
            className="btn btn-secondary btn-sm"
            title="Switch karaoke or original (M)"
            onClick={shortcuts.switchMix}
          >
            {mixLabel}
          </button>
          {hasLyrics && (
            <button
              className="icon-btn"
              aria-label="Subtitles"
              aria-pressed={captionsEnabled}
              title="Subtitles (C)"
              onClick={shortcuts.toggleCaptions}
            >
              <Captions size={18} />
            </button>
          )}
          <button
            className="icon-btn"
            aria-label={full ? "Exit fullscreen" : "Fullscreen"}
            onClick={fullscreen}
          >
            {full ? (
              <Minimize size={18} aria-hidden="true" />
            ) : (
              <Expand size={18} aria-hidden="true" />
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
