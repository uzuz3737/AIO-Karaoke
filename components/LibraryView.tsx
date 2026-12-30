"use client";

import YouTubePreview from "./YouTubePreview";

import { useMemo, useState } from "react";
import { formatDuration, isJobActive, isRecordingReady } from "../lib/format";
import type { LibraryFilter, ProcessingJob, Recording } from "../types";
import ConfirmButton from "./ConfirmButton";
import { LibraryIcon, MusicIcon, PlayIcon, SearchIcon, SparklesIcon } from "./Icons";
import { entry, type Playback } from "../hooks/usePlayback";

interface LibraryViewProps {
  recordings: Recording[];
  jobs: ProcessingJob[];
  loading: boolean;
  activeRecordingId: number | null;
  deletingRecordingId: number | null;
  player: Playback;
  onPrepareRecording: (recording: Recording) => void;
  onDeleteRecording: (recording: Recording) => void;
  onGoDiscover: () => void;
  onGoQueue: () => void;
}

export default function LibraryView({
  recordings,
  jobs,
  loading,
  activeRecordingId,
  deletingRecordingId,
  player,
  onPrepareRecording,
  onDeleteRecording,
  onGoDiscover,
  onGoQueue,
}: LibraryViewProps) {
  const [filterText, setFilterText] = useState("");
  const [statusFilter, setStatusFilter] = useState<LibraryFilter>("all");

  const readyRecordings = useMemo(() => recordings.filter(isRecordingReady), [recordings]);

  const filteredRecordings = useMemo(() => {
    const term = filterText.trim().toLowerCase();
    return recordings.filter((rec) => {
      const ready = isRecordingReady(rec);
      if (statusFilter === "ready" && !ready) return false;
      if (statusFilter === "unprocessed" && ready) return false;
      if (!term) return true;
      return rec.title.toLowerCase().includes(term) || rec.artist.toLowerCase().includes(term);
    });
  }, [recordings, filterText, statusFilter]);

  function getActiveJob(recordingId: number): ProcessingJob | undefined {
    return jobs.find((job) => job.recording_id === recordingId && isJobActive(job));
  }

  if (loading) {
    return (
      <section className="panel">
        <div className="empty-state" role="status">
          <span className="spinner spinner-lg" aria-hidden="true" />
          <h3>Loading your library…</h3>
        </div>
      </section>
    );
  }

  if (recordings.length === 0) {
    return (
      <section className="panel">
        <div className="empty-state">
          <div className="empty-icon">
            <LibraryIcon size={24} />
          </div>
          <h3>Your karaoke library is empty</h3>
          <p>
            Search YouTube metadata or paste a video URL in Discover to save your first recording.
          </p>
          <button type="button" className="btn btn-primary" onClick={onGoDiscover}>
            <SearchIcon size={15} />
            <span>Discover songs</span>
          </button>
        </div>
      </section>
    );
  }

  return (
    <section className="panel library-list-panel" aria-label="Saved recordings">
      <div className="panel-header">
        <div>
          <h2>Recordings</h2>
          <p className="panel-subtitle">
            {readyRecordings.length} of {recordings.length} ready for karaoke
          </p>
        </div>
      </div>

      <div className="library-controls">
        <div className="compact-search">
          <SearchIcon size={15} className="search-leading-icon" />
          <label htmlFor="library-filter" className="sr-only">
            Filter recordings
          </label>
          <input
            id="library-filter"
            type="search"
            placeholder="Filter library…"
            value={filterText}
            onChange={(event) => setFilterText(event.target.value)}
          />
        </div>

        <div className="filter-pills" role="tablist" aria-label="Filter by status">
          {(
            [
              { id: "all", label: "All", count: recordings.length },
              { id: "ready", label: "Ready", count: readyRecordings.length },
              {
                id: "unprocessed",
                label: "Pending",
                count: recordings.length - readyRecordings.length,
              },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={statusFilter === tab.id}
              className={statusFilter === tab.id ? "filter-pill active" : "filter-pill"}
              onClick={() => setStatusFilter(tab.id)}
            >
              <span>{tab.label}</span>
              <span className="filter-count mono">{tab.count}</span>
            </button>
          ))}
        </div>
      </div>

      {filteredRecordings.length === 0 ? (
        <div className="empty-state empty-compact">
          <p>No recordings match your current filter.</p>
        </div>
      ) : (
        <div className="recording-list">
          {filteredRecordings.map((recording) => {
            const ready = isRecordingReady(recording);
            const activeJob = getActiveJob(recording.id);
            const isPlaying = activeRecordingId === recording.id;

            return (
              <article
                key={recording.id}
                className={isPlaying ? "recording-row active" : "recording-row"}
              >
                <button
                  type="button"
                  className="recording-row-main"
                  disabled={ready && !player.ready}
                  onClick={() => {
                    if (ready && player.ready) player.now(entry(recording));
                    else if (activeJob) onGoQueue();
                    else onPrepareRecording(recording);
                  }}
                >
                  <div className="recording-thumb-wrap">
                    {recording.thumbnail_url ? (
                      <img
                        src={recording.thumbnail_url}
                        alt=""
                        className="recording-thumb"
                        loading="lazy"
                      />
                    ) : (
                      <div className="recording-thumb thumb-placeholder">
                        <MusicIcon size={16} />
                      </div>
                    )}
                    {isPlaying && (
                      <div className="thumb-active-overlay" aria-hidden="true">
                        <PlayIcon size={14} />
                      </div>
                    )}
                  </div>
                  <div className="recording-row-copy">
                    <strong>{recording.title}</strong>
                    <span>
                      {recording.artist || "Unknown artist"}
                      {recording.duration ? ` · ${formatDuration(recording.duration)}` : ""}
                    </span>
                  </div>
                </button>

                <div className="recording-row-meta">
                  <YouTubePreview url={recording.source_url} title={recording.title} pause={player.pause} small />
                  {ready ? (
                    <>
                      <button
                        className="btn btn-secondary btn-xs"
                        disabled={!player.ready}
                        onClick={() => player.append([entry(recording)])}
                      >
                        + Queue
                      </button>
                      <button
                        className="btn btn-subtle btn-xs"
                        disabled={!player.ready}
                        onClick={() => player.append([entry(recording)], true)}
                      >
                        Play next
                      </button>
                    </>
                  ) : activeJob ? (
                    <button type="button" className="pill pill-blue pill-btn" onClick={onGoQueue}>
                      {activeJob.progress}%
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-subtle btn-xs"
                      onClick={() => onPrepareRecording(recording)}
                    >
                      <SparklesIcon size={12} />
                      <span>Process</span>
                    </button>
                  )}
                  <ConfirmButton
                    iconOnly
                    label={`Delete ${recording.title}`}
                    confirmLabel="Delete?"
                    busyLabel="Deleting…"
                    busy={deletingRecordingId === recording.id}
                    disabled={Boolean(activeJob)}
                    title={
                      activeJob
                        ? "Wait for processing to finish before deleting"
                        : `Delete ${recording.title}`
                    }
                    ariaLabel={`Delete ${recording.title}`}
                    onConfirm={() => onDeleteRecording(recording)}
                  />
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
