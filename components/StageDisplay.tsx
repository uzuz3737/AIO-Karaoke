import { useEffect, useRef, useState, type RefObject } from "react";
import { Captions, Expand, Minimize, SkipBack, SkipForward } from "lucide-react";
import type { Recording } from "../types";
import { MicIcon, PauseIcon, PlayIcon } from "./Icons";

export function StageCaption({ text }: { text: string }) {
  return text ? (
    <div className="stage-caption">
      <span>{text}</span>
    </div>
  ) : null;
}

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
  recording: Recording;
  sourceVideo: () => HTMLVideoElement | null | undefined;
  shortcuts: Omit<StageShortcuts, "fullscreen">;
  playing: boolean;
  currentTitle: string;
  nextTitle: string;
  mixLabel: string;
  caption: string;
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
  shortcuts,
  playing,
  currentTitle,
  nextTitle,
  mixLabel,
  caption,
  captionsEnabled,
  hasLyrics,
  previous,
  next,
  report,
}: TvProps) {
  const root = useRef<HTMLDivElement>(null);
  const mirror = useRef<HTMLVideoElement>(null);
  const [showVideo, setShowVideo] = useState(false);
  const { full, controlsVisible, revealControls } = useStageDisplay(root);
  const fullscreen = () => void toggleFullscreen(root.current, report);

  useEffect(() => {
    function sync() {
      if (win.closed || !mirror.current) return;
      const video = mirror.current;
      const original = sourceVideo();
      const url = original?.currentSrc || original?.src;
      if (!original || !url) {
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
      }
      if (video.error || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return;
      setShowVideo(true);
      if (Math.abs(video.currentTime - original.currentTime) > 0.16) {
        video.currentTime = original.currentTime;
      }
      if (original.paused) video.pause();
      else if (video.paused) void video.play().catch(() => {});
    }
    sync();
    const timer = win.setInterval(sync, 140);
    return () => {
      if (!win.closed) win.clearInterval(timer);
    };
  }, [sourceVideo, win]);

  useEffect(() => {
    const keys = (event: KeyboardEvent) =>
      handleStageKey(event, {
        ...shortcuts,
        fullscreen: () => void toggleFullscreen(root.current, report),
      });
    win.addEventListener("keydown", keys);
    return () => win.removeEventListener("keydown", keys);
  }, [win, shortcuts, report]);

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
      {!showVideo && <StageArtwork recording={recording} />}
      <StageCaption text={caption} />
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
