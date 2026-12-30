"use client";

import { formatDuration, isRecordingReady } from "../lib/format";
import type { Recording } from "../types";
import { CheckIcon, MusicIcon, PlayIcon, SparklesIcon, XIcon } from "./Icons";

interface SelectionBarProps {
  recording: Recording;
  allowDownload: boolean;
  processing: boolean;
  hasActiveJob: boolean;
  onAllowDownloadChange: (checked: boolean) => void;
  onProcess: () => void;
  onOpenStudio: (recording: Recording) => void;
  onViewQueue: () => void;
  onDismiss: () => void;
}

export default function SelectionBar({
  recording,
  allowDownload,
  processing,
  hasActiveJob,
  onAllowDownloadChange,
  onProcess,
  onOpenStudio,
  onViewQueue,
  onDismiss,
}: SelectionBarProps) {
  const ready = isRecordingReady(recording);
  const needsDownload = !recording.local_audio_path && !recording.normalized_path;

  return (
    <section className="selection-card" aria-label="Selected recording">
      <div className="selection-header">
        <div className="selection-media">
          {recording.thumbnail_url ? (
            <img
              src={recording.thumbnail_url}
              alt=""
              className="selection-thumb"
            />
          ) : (
            <div className="selection-thumb thumb-placeholder">
              <MusicIcon size={20} />
            </div>
          )}
          <div className="selection-info">
            <div className="selection-eyebrow">
              <span>Selected recording</span>
              {ready && <span className="pill pill-lime">Ready</span>}
              {!ready && hasActiveJob && (
                <span className="pill pill-blue">Processing</span>
              )}
            </div>
            <h3>{recording.title}</h3>
            <p className="selection-meta">
              <span>{recording.artist || "Unknown artist"}</span>
              {recording.duration ? (
                <>
                  <span aria-hidden="true">·</span>
                  <span className="mono">{formatDuration(recording.duration)}</span>
                </>
              ) : null}
            </p>
          </div>
        </div>

        <button
          type="button"
          className="icon-btn"
          aria-label="Clear selection"
          onClick={onDismiss}
        >
          <XIcon size={16} />
        </button>
      </div>

      <div className="selection-footer">
        {ready ? (
          <>
            <p className="selection-note">
              Vocal and instrumental stems are already saved locally.
            </p>
            <div className="selection-actions">
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => onOpenStudio(recording)}
              >
                <PlayIcon size={14} />
                <span>Open in Studio</span>
              </button>
            </div>
          </>
        ) : hasActiveJob ? (
          <>
            <p className="selection-note">
              This recording is currently moving through the processing pipeline.
            </p>
            <div className="selection-actions">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={onViewQueue}
              >
                View in Queue
              </button>
            </div>
          </>
        ) : (
          <>
            {needsDownload ? (
              <label
                className={
                  allowDownload ? "permission-card checked" : "permission-card"
                }
              >
                <input
                  type="checkbox"
                  checked={allowDownload}
                  onChange={(event) => onAllowDownloadChange(event.target.checked)}
                />
                <span className="permission-check" aria-hidden="true">
                  {allowDownload && <CheckIcon size={12} />}
                </span>
                <span className="permission-copy">
                  I confirm I have permission to download this recording&apos;s
                  audio for local processing. No video will be saved.
                </span>
              </label>
            ) : (
              <p className="selection-note">
                Local source is available. Ready to normalize and separate stems.
              </p>
            )}
            <div className="selection-actions">
              <button
                type="button"
                className="btn btn-primary"
                onClick={onProcess}
                disabled={processing || (needsDownload && !allowDownload)}
              >
                <SparklesIcon size={15} />
                <span>{processing ? "Starting…" : "Process recording"}</span>
              </button>
            </div>
          </>
        )}
      </div>
    </section>
  );
}
