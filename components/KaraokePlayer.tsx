"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { formatAudioSpec, formatDuration } from "../lib/format";
import type { AudioMode, Recording } from "../types";
import {
  MaximizeIcon,
  MicIcon,
  MinimizeIcon,
  MusicIcon,
  PauseIcon,
  PlayIcon,
  VolumeIcon,
  VolumeMuteIcon,
} from "./Icons";

const MODE_OPTIONS: Array<{
  id: AudioMode;
  label: string;
  description: string;
}> = [
  { id: "full", label: "Full V+I", description: "Original mix" },
  { id: "instrumental", label: "Instrumental", description: "Karaoke mode" },
  { id: "vocals", label: "Vocals", description: "Guide track" },
];

export default function KaraokePlayer({ recording }: { recording: Recording }) {
  const playerRef = useRef<HTMLDivElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const fullAudioRef = useRef<HTMLAudioElement>(null);
  const instrumentalAudioRef = useRef<HTMLAudioElement>(null);
  const vocalsAudioRef = useRef<HTMLAudioElement>(null);

  const [mode, setMode] = useState<AudioMode>("instrumental");
  const [videoAvailable, setVideoAvailable] = useState(true);
  const [audioFallback, setAudioFallback] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(recording.duration ?? 0);
  const [volume, setVolume] = useState(0.9);
  const [isMuted, setIsMuted] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);

  const useVideo = videoAvailable && !audioFallback;
  const spec = formatAudioSpec(recording);

  const getStemRefs = useCallback(() => {
    return {
      full: fullAudioRef.current,
      instrumental: instrumentalAudioRef.current,
      vocals: vocalsAudioRef.current,
    };
  }, []);

  const applyVolumeAndMute = useCallback(
    (activeMode: AudioMode, nextVolume: number, nextMuted: boolean) => {
      const stems = getStemRefs();
      const map: Array<[AudioMode, HTMLAudioElement | null]> = [
        ["full", stems.full],
        ["instrumental", stems.instrumental],
        ["vocals", stems.vocals],
      ];
      for (const [key, audio] of map) {
        if (!audio) continue;
        audio.volume = nextVolume;
        audio.muted = nextMuted || key !== activeMode;
      }
    },
    [getStemRefs]
  );

  useEffect(() => {
    applyVolumeAndMute(mode, volume, isMuted);
  }, [mode, volume, isMuted, applyVolumeAndMute]);

  const pauseAllAudio = useCallback(() => {
    const stems = getStemRefs();
    stems.full?.pause();
    stems.instrumental?.pause();
    stems.vocals?.pause();
  }, [getStemRefs]);

  const syncAllAudioToTime = useCallback(
    (targetTime: number, threshold = 0.08) => {
      const stems = getStemRefs();
      for (const audio of [stems.full, stems.instrumental, stems.vocals]) {
        if (!audio || audio.readyState < 1) continue;
        if (Math.abs(audio.currentTime - targetTime) > threshold) {
          audio.currentTime = targetTime;
        }
      }
    },
    [getStemRefs]
  );

  const activateAudioFallback = useCallback(() => {
    setAudioFallback(true);
    pauseAllAudio();
    setPlaying(false);
  }, [pauseAllAudio]);

  const handleTogglePlay = useCallback(() => {
    const video = videoRef.current;
    const stems = getStemRefs();
    const activeAudio = stems[mode];

    if (useVideo && video) {
      if (video.paused) {
        syncAllAudioToTime(video.currentTime, 0.05);
        void video.play().catch(() => {
          setPlaying(false);
        });
      } else {
        video.pause();
      }
      return;
    }

    if (!activeAudio) return;
    if (activeAudio.paused) {
      syncAllAudioToTime(activeAudio.currentTime, 0.05);
      for (const audio of [stems.full, stems.instrumental, stems.vocals]) {
        if (audio) void audio.play().catch(() => setPlaying(false));
      }
      setPlaying(true);
    } else {
      pauseAllAudio();
      setPlaying(false);
    }
  }, [getStemRefs, mode, useVideo, syncAllAudioToTime, pauseAllAudio]);

  const handleSeek = useCallback(
    (nextTime: number) => {
      setCurrentTime(nextTime);
      const video = videoRef.current;
      if (useVideo && video) {
        video.currentTime = nextTime;
      }
      syncAllAudioToTime(nextTime, 0);
    },
    [useVideo, syncAllAudioToTime]
  );

  const handleModeChange = useCallback(
    (nextMode: AudioMode) => {
      if (nextMode === mode) return;
      const stems = getStemRefs();
      const currentAudio = stems[mode];
      const nextAudio = stems[nextMode];

      if (!useVideo && currentAudio && nextAudio) {
        const position = currentAudio.currentTime;
        if (nextAudio.readyState >= 1) {
          nextAudio.currentTime = position;
        }
        if (!currentAudio.paused && nextAudio.paused) {
          void nextAudio.play().catch(() => {});
        }
      } else if (useVideo && videoRef.current) {
        syncAllAudioToTime(videoRef.current.currentTime, 0.05);
      }

      setMode(nextMode);
    },
    [mode, useVideo, getStemRefs, syncAllAudioToTime]
  );

  const handleToggleFullscreen = useCallback(async () => {
    const container = playerRef.current;
    if (!container) return;
    try {
      if (document.fullscreenElement === container) {
        await document.exitFullscreen();
      } else if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else if (container.requestFullscreen) {
        await container.requestFullscreen();
      }
    } catch {
      // Browser rejected fullscreen request
    }
  }, []);

  useEffect(() => {
    function onFullscreenChange() {
      setIsFullscreen(document.fullscreenElement === playerRef.current);
    }
    document.addEventListener("fullscreenchange", onFullscreenChange);
    return () => document.removeEventListener("fullscreenchange", onFullscreenChange);
  }, []);

  // Keyboard shortcuts: Space (play/pause), M (toggle Instrumental / Full V+I), F (fullscreen)
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (event.code === "Space" && target?.tagName !== "BUTTON") {
        event.preventDefault();
        handleTogglePlay();
      } else if (event.key.toLowerCase() === "m" && !event.metaKey && !event.ctrlKey) {
        event.preventDefault();
        handleModeChange(mode === "instrumental" ? "full" : "instrumental");
      } else if (event.key.toLowerCase() === "f" && !event.metaKey && !event.ctrlKey) {
        event.preventDefault();
        void handleToggleFullscreen();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleTogglePlay, handleModeChange, handleToggleFullscreen, mode]);

  const progressPercent =
    duration > 0 ? Math.min(100, Math.max(0, (currentTime / duration) * 100)) : 0;

  return (
    <div
      ref={playerRef}
      className={isFullscreen ? "studio-player is-fullscreen" : "studio-player"}
    >
      <div className="stage-viewport">
        {useVideo && (
          <video
            ref={videoRef}
            className="stage-video"
            src={api.videoUrl(recording.id)}
            poster={recording.thumbnail_url ?? undefined}
            muted
            playsInline
            preload="metadata"
            aria-label={`Video stage for ${recording.title}`}
            onClick={handleTogglePlay}
            onError={() => {
              setVideoAvailable(false);
              pauseAllAudio();
              setPlaying(false);
            }}
            onLoadedMetadata={(event) => {
              const videoDuration = event.currentTarget.duration;
              if (Number.isFinite(videoDuration) && videoDuration > 0) {
                setDuration(videoDuration);
              }
            }}
            onPlay={() => {
              const video = videoRef.current;
              const stems = getStemRefs();
              if (video) syncAllAudioToTime(video.currentTime, 0.08);
              for (const audio of [stems.full, stems.instrumental, stems.vocals]) {
                if (audio) void audio.play().catch(() => activateAudioFallback());
              }
              setPlaying(true);
            }}
            onPause={() => {
              pauseAllAudio();
              setPlaying(false);
            }}
            onSeeked={() => {
              const video = videoRef.current;
              if (video) {
                setCurrentTime(video.currentTime);
                syncAllAudioToTime(video.currentTime, 0.05);
              }
            }}
            onTimeUpdate={() => {
              const video = videoRef.current;
              if (video) {
                setCurrentTime(video.currentTime);
                syncAllAudioToTime(video.currentTime, 0.12);
              }
            }}
            onEnded={() => {
              pauseAllAudio();
              setPlaying(false);
            }}
          />
        )}

        {!useVideo && (
          <div className="stage-artwork" onClick={handleTogglePlay}>
            {recording.thumbnail_url ? (
              <>
                <img
                  src={recording.thumbnail_url}
                  alt=""
                  className="stage-artwork-blur"
                />
                <div className="stage-artwork-scrim" />
                <img
                  src={recording.thumbnail_url}
                  alt=""
                  className="stage-artwork-cover"
                />
              </>
            ) : (
              <div className="stage-artwork-fallback">
                <div className="stage-glyph">
                  <MicIcon size={36} />
                </div>
                <span>Audio-only track</span>
              </div>
            )}
          </div>
        )}

        <div className="stage-top-overlay">
          <span className="pill pill-stage">
            {mode === "instrumental" ? (
              <MicIcon size={12} />
            ) : (
              <MusicIcon size={12} />
            )}
            <span>
              {mode === "instrumental"
                ? "Karaoke · Instrumental"
                : mode === "vocals"
                  ? "Vocals guide"
                  : "Full V+I"}
            </span>
          </span>
        </div>
      </div>

      {/* Hidden synchronized stems */}
      <audio
        ref={fullAudioRef}
        src={api.audioUrl(recording.id, "normalized")}
        preload="auto"
        muted={isMuted || mode !== "full"}
        onLoadedMetadata={(event) => {
          if (!useVideo && Number.isFinite(event.currentTarget.duration)) {
            setDuration(event.currentTarget.duration);
          }
        }}
        onTimeUpdate={(event) => {
          if (!useVideo && mode === "full") {
            setCurrentTime(event.currentTarget.currentTime);
          }
        }}
        onEnded={() => {
          if (useVideo) videoRef.current?.pause();
          pauseAllAudio();
          setPlaying(false);
        }}
        onError={() => {
          if (useVideo) activateAudioFallback();
        }}
      />
      <audio
        ref={instrumentalAudioRef}
        src={api.audioUrl(recording.id, "instrumental")}
        preload="auto"
        muted={isMuted || mode !== "instrumental"}
        onLoadedMetadata={(event) => {
          if (!useVideo && Number.isFinite(event.currentTarget.duration)) {
            setDuration(event.currentTarget.duration);
          }
        }}
        onTimeUpdate={(event) => {
          if (!useVideo && mode === "instrumental") {
            setCurrentTime(event.currentTarget.currentTime);
          }
        }}
        onEnded={() => {
          if (useVideo) videoRef.current?.pause();
          pauseAllAudio();
          setPlaying(false);
        }}
        onError={() => {
          if (useVideo) activateAudioFallback();
        }}
      />
      <audio
        ref={vocalsAudioRef}
        src={api.audioUrl(recording.id, "vocals")}
        preload="auto"
        muted={isMuted || mode !== "vocals"}
        onTimeUpdate={(event) => {
          if (!useVideo && mode === "vocals") {
            setCurrentTime(event.currentTarget.currentTime);
          }
        }}
        onEnded={() => {
          if (useVideo) videoRef.current?.pause();
          pauseAllAudio();
          setPlaying(false);
        }}
      />

      <div className="stage-controls">
        <div className="stage-meta-row">
          <div className="stage-track-info">
            <h2>{recording.title}</h2>
            <p>{recording.artist || "Unknown artist"}</p>
          </div>
          <div className="stage-specs">
            {spec && <span className="pill pill-subtle mono">{spec}</span>}
            {recording.model_name && (
              <span className="pill pill-subtle">{recording.model_name}</span>
            )}
          </div>
        </div>

        <div className="scrubber-row">
          <span className="timecode mono">{formatDuration(currentTime)}</span>
          <input
            type="range"
            className="scrubber"
            min={0}
            max={duration || 0}
            step={0.1}
            value={Math.min(currentTime, duration || 0)}
            disabled={duration <= 0}
            aria-label="Seek position"
            style={{ "--fill": `${progressPercent}%` } as React.CSSProperties}
            onChange={(event) => handleSeek(Number(event.target.value))}
          />
          <span className="timecode mono">{formatDuration(duration)}</span>
        </div>

        <div className="transport-row">
          <div className="transport-left">
            <button
              type="button"
              className="play-button"
              aria-label={playing ? "Pause playback" : "Start playback"}
              onClick={handleTogglePlay}
            >
              {playing ? <PauseIcon size={18} /> : <PlayIcon size={18} />}
            </button>

            <div className="volume-control">
              <button
                type="button"
                className="icon-btn"
                aria-label={isMuted || volume === 0 ? "Unmute" : "Mute"}
                onClick={() => setIsMuted((prev) => !prev)}
              >
                {isMuted || volume === 0 ? (
                  <VolumeMuteIcon size={17} />
                ) : (
                  <VolumeIcon size={17} />
                )}
              </button>
              <input
                type="range"
                className="volume-slider"
                min={0}
                max={1}
                step={0.01}
                value={isMuted ? 0 : volume}
                aria-label="Volume"
                style={
                  {
                    "--fill": `${(isMuted ? 0 : volume) * 100}%`,
                  } as React.CSSProperties
                }
                onChange={(event) => {
                  const next = Number(event.target.value);
                  setVolume(next);
                  if (next > 0 && isMuted) setIsMuted(false);
                }}
              />
            </div>
          </div>

          <div className="transport-right">
            <div
              className="stem-switcher"
              role="group"
              aria-label="Audio stem mode"
            >
              {MODE_OPTIONS.map((option) => (
                <button
                  key={option.id}
                  type="button"
                  className={
                    mode === option.id ? "stem-pill active" : "stem-pill"
                  }
                  aria-pressed={mode === option.id}
                  title={option.description}
                  onClick={() => handleModeChange(option.id)}
                >
                  {option.label}
                </button>
              ))}
            </div>

            <button
              type="button"
              className="icon-btn"
              aria-label={isFullscreen ? "Exit fullscreen" : "Enter fullscreen"}
              title={isFullscreen ? "Exit fullscreen (F)" : "Fullscreen (F)"}
              onClick={() => void handleToggleFullscreen()}
            >
              {isFullscreen ? (
                <MinimizeIcon size={17} />
              ) : (
                <MaximizeIcon size={17} />
              )}
            </button>
          </div>
        </div>

        <div className="stage-hints">
          <span>
            <kbd>Space</kbd> Play / Pause
          </span>
          <span>
            <kbd>M</kbd> Toggle Instrumental / Full
          </span>
          <span>
            <kbd>F</kbd> Fullscreen
          </span>
          {(!videoAvailable || audioFallback) && (
            <span className="hint-warn">
              {!videoAvailable
                ? "Audio-only source (no video stream)"
                : "Switched to audio-only playback"}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
