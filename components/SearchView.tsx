"use client";

import YouTubePreview from "./YouTubePreview";

import type { FormEvent } from "react";
import {
  formatDuration,
  isJobActive,
  isRecordingReady,
  isYouTubeUrlInput,
} from "../lib/format";
import type { AppView, ProcessingJob, Recording, SearchResult } from "../types";
import {
  LinkIcon,
  MusicIcon,
  PlayIcon,
  SearchIcon,
  XIcon,
} from "./Icons";
import SelectionBar from "./SelectionBar";

interface SearchViewProps {
  query: string;
  onQueryChange: (value: string) => void;
  pause: () => void;
  onSearch: (event: FormEvent) => void;
  searching: boolean;
  hasSearched: boolean;
  results: SearchResult[];
  recordings: Recording[];
  jobs: ProcessingJob[];
  selected: Recording | null;
  selectingId: string | null;
  allowDownload: boolean;
  processing: boolean;
  onSelectResult: (result: SearchResult) => void;
  onAllowDownloadChange: (checked: boolean) => void;
  onProcess: () => void;
  onOpenStudio: (recording: Recording) => void;
  onClearSelection: () => void;
  onNavigate: (view: AppView) => void;
}

export default function SearchView({
  query,
  onQueryChange,
  pause,
  onSearch,
  searching,
  hasSearched,
  results,
  recordings,
  jobs,
  selected,
  selectingId,
  allowDownload,
  processing,
  onSelectResult,
  onAllowDownloadChange,
  onProcess,
  onOpenStudio,
  onClearSelection,
  onNavigate,
}: SearchViewProps) {
  const isUrl = isYouTubeUrlInput(query);
  const readyCount = recordings.filter(isRecordingReady).length;
  const activeJobCount = jobs.filter(isJobActive).length;
  const selectedHasActiveJob = selected
    ? jobs.some((job) => job.recording_id === selected.id && isJobActive(job))
    : false;

  function findExistingRecording(url: string): Recording | undefined {
    return recordings.find((item) => item.source_url === url);
  }

  return (
    <div className="view-stack">
      <section className="hero-panel">
        <div className="hero-eyebrow">
          <span className="pill pill-subtle">Metadata-only search</span>
          <span className="hero-hint">Nothing downloads until you confirm</span>
        </div>
        <h2 className="hero-title">Turn any song into a karaoke track</h2>
        <p className="hero-subtitle">
          Search YouTube by title or artist, or paste a direct video URL to prepare
          vocal and instrumental stems locally.
        </p>

        <form className="search-bar" onSubmit={onSearch} role="search">
          <div className="search-input-wrap">
            {isUrl ? (
              <LinkIcon size={18} className="search-leading-icon accent" />
            ) : (
              <SearchIcon size={18} className="search-leading-icon" />
            )}
            <label htmlFor="song-search" className="sr-only">
              Song title, artist, or YouTube URL
            </label>
            <input
              id="song-search"
              type="search"
              autoComplete="off"
              placeholder="Search song title, artist, or paste a YouTube URL…"
              value={query}
              onChange={(event) => onQueryChange(event.target.value)}
            />
            {isUrl && <span className="url-chip">YouTube URL</span>}
            {query && (
              <button
                type="button"
                className="search-clear"
                aria-label="Clear search query"
                onClick={() => onQueryChange("")}
              >
                <XIcon size={14} />
              </button>
            )}
          </div>
          <button
            type="submit"
            className="btn btn-primary btn-lg"
            disabled={searching || !query.trim()}
          >
            {searching ? (
              <>
                <span className="spinner" aria-hidden="true" />
                <span>Searching…</span>
              </>
            ) : (
              <span>{isUrl ? "Lookup URL" : "Search"}</span>
            )}
          </button>
        </form>

        <div className="stats-strip">
          <button
            type="button"
            className="stat-card"
            onClick={() => onNavigate("library")}
          >
            <span className="stat-label">Library</span>
            <strong className="stat-value mono">{recordings.length}</strong>
            <span className="stat-meta">Saved recordings</span>
          </button>
          <button
            type="button"
            className="stat-card"
            onClick={() => onNavigate("library")}
          >
            <span className="stat-label">Ready to sing</span>
            <strong className="stat-value stat-accent mono">{readyCount}</strong>
            <span className="stat-meta">Separated stems</span>
          </button>
          <button
            type="button"
            className="stat-card"
            onClick={() => onNavigate("queue")}
          >
            <span className="stat-label">Active queue</span>
            <strong
              className={
                activeJobCount > 0 ? "stat-value stat-blue mono" : "stat-value mono"
              }
            >
              {activeJobCount}
            </strong>
            <span className="stat-meta">
              {activeJobCount > 0 ? "Processing now" : "Idle"}
            </span>
          </button>
        </div>
      </section>

      {selected && (
        <SelectionBar
          recording={selected}
          allowDownload={allowDownload}
          processing={processing}
          hasActiveJob={selectedHasActiveJob}
          onAllowDownloadChange={onAllowDownloadChange}
          onProcess={onProcess}
          onOpenStudio={onOpenStudio}
          onViewQueue={() => onNavigate("queue")}
          onDismiss={onClearSelection}
        />
      )}

      {hasSearched && (
        <section className="panel" aria-label="Search results">
          <div className="panel-header">
            <div>
              <h2>Results</h2>
              <p className="panel-subtitle">
                Pick a recording to add it to your library and confirm processing.
              </p>
            </div>
            <span className="pill pill-subtle mono">
              {results.length} {results.length === 1 ? "match" : "matches"}
            </span>
          </div>

          {results.length === 0 ? (
            <div className="empty-state" role="status">
              <div className="empty-icon">
                <SearchIcon size={22} />
              </div>
              <h3>No matching recordings</h3>
              <p>Try a different song title, artist name, or direct YouTube URL.</p>
            </div>
          ) : (
            <div className="result-grid">
              {results.map((result) => {
                const existing = findExistingRecording(result.url);
                const ready = existing ? isRecordingReady(existing) : false;
                const isSelected = selected?.source_url === result.url;
                const isBusy = selectingId === result.video_id;

                return (
                  <article
                    key={result.video_id}
                    className={isSelected ? "result-card selected" : "result-card"}
                  >
                    <div className="result-thumb-wrap">
                      {result.thumbnail_url ? (
                        <img
                          className="result-thumb"
                          src={result.thumbnail_url}
                          alt=""
                          loading="lazy"
                        />
                      ) : (
                        <div className="result-thumb thumb-placeholder">
                          <MusicIcon size={22} />
                        </div>
                      )}
                      {result.duration ? (
                        <span className="duration-badge mono">
                          {formatDuration(result.duration)}
                        </span>
                      ) : null}
                      {existing && (
                        <span
                          className={
                            ready
                              ? "corner-badge pill-lime"
                              : "corner-badge pill-subtle"
                          }
                        >
                          {ready ? "Ready" : "In library"}
                        </span>
                      )}
                    </div>

                    <div className="result-body">
                      <h3 className="result-title">{result.title}</h3>
                      <p className="result-channel">{result.channel || "YouTube"}</p>
                      <div className="result-actions">
                        <YouTubePreview url={result.url} title={result.title} pause={pause} />
                        {existing && ready ? (
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            onClick={() => onOpenStudio(existing)}
                          >
                            <PlayIcon size={12} />
                            <span>Open in Studio</span>
                          </button>
                        ) : (
                          <button
                            type="button"
                            className={
                              isSelected
                                ? "btn btn-secondary btn-sm"
                                : "btn btn-subtle btn-sm"
                            }
                            disabled={isBusy}
                            onClick={() => onSelectResult(result)}
                          >
                            {isBusy
                              ? "Saving…"
                              : isSelected
                                ? "Selected"
                                : existing
                                  ? "Manage"
                                  : "Select"}
                          </button>
                        )}
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
