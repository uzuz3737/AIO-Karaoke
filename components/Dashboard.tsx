"use client";

import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../lib/api";
import { isJobActive, isJobFinished } from "../lib/format";
import type {
  AppView,
  BannerNotice,
  Health,
  ProcessingJob,
  Recording,
  SearchResult,
} from "../types";
import { AlertIcon, CheckIcon, RefreshIcon, XIcon } from "./Icons";
import LibraryView from "./LibraryView";
import QueueView from "./QueueView";
import SearchView from "./SearchView";
import SettingsView from "./SettingsView";
import { entry, usePlayback } from "../hooks/usePlayback";
import Setlist from "./Setlist";
import KaraokePlayer from "./KaraokePlayer";
import Sidebar from "./Sidebar";

const VALID_VIEWS: AppView[] = ["discover", "library", "playback", "queue", "settings"];

const VIEW_META: Record<AppView, { title: string; subtitle: string }> = {
  discover: {
    title: "Discover",
    subtitle: "Search YouTube metadata or paste a video link to import.",
  },
  library: {
    title: "Studio Library",
    subtitle: "Play separated stems and switch seamlessly between mixes.",
  },
  playback: { title: "Up next", subtitle: "Arrange songs, assign singers and save playlists." },
  queue: {
    title: "Processing Queue",
    subtitle: "Monitor downloads, normalization, and vocal separation.",
  },
  settings: {
    title: "Settings",
    subtitle: "Configure your separation engine and inspect local tooling.",
  },
};

function readViewFromHash(): AppView {
  if (typeof window === "undefined") return "discover";
  const hash = window.location.hash.replace("#", "").toLowerCase();
  if (hash === "search" || hash === "home") return "discover";
  return VALID_VIEWS.includes(hash as AppView) ? (hash as AppView) : "discover";
}

export default function Dashboard() {
  const [activeView, setActiveView] = useState<AppView>("discover");
  const [jobs, setJobs] = useState<ProcessingJob[]>([]);
  const [recordings, setRecordings] = useState<Recording[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [hasSearched, setHasSearched] = useState(false);
  const [searching, setSearching] = useState(false);

  const [selected, setSelected] = useState<Recording | null>(null);
  const [selectingId, setSelectingId] = useState<string | null>(null);
  const [allowDownload, setAllowDownload] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [clearingJobs, setClearingJobs] = useState(false);

  const [deletingRecordingId, setDeletingRecordingId] = useState<number | null>(null);
  const [notice, setNotice] = useState<BannerNotice | null>(null);

  const noticeSeq = useRef(0);
  const completedNotified = useRef<Set<number>>(new Set());

  const showNotice = useCallback(
    (tone: BannerNotice["tone"], message: string, actionLabel?: string, onAction?: () => void) => {
      noticeSeq.current += 1;
      setNotice({
        id: noticeSeq.current,
        tone,
        message,
        actionLabel,
        onAction,
      });
    },
    [],
  );

  const player = usePlayback(recordings, (message) => showNotice("info", message));
  const navigate = useCallback((view: AppView) => {
    setActiveView(view);
    if (typeof window !== "undefined") {
      window.history.replaceState(null, "", `#${view}`);
    }
  }, []);

  useEffect(() => {
    setActiveView(readViewFromHash());
    const onHashChange = () => setActiveView(readViewFromHash());
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const load = useCallback(
    async (options: { silent?: boolean } = {}) => {
      if (!options.silent) setRefreshing(true);
      try {
        const [nextHealth, nextJobs, nextRecordings] = await Promise.all([
          api.getHealth(),
          api.getJobs(),
          api.getRecordings(),
        ]);
        setHealth(nextHealth);
        setJobs(nextJobs);
        setRecordings(nextRecordings);
      } catch (cause) {
        if (!options.silent) {
          showNotice(
            "error",
            cause instanceof Error ? cause.message : "Backend is unavailable",
            "Retry",
            () => void load(),
          );
        }
        setHealth(null);
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [showNotice],
  );

  useEffect(() => {
    void load();
  }, [load]);

  const activeJobCount = useMemo(() => jobs.filter(isJobActive).length, [jobs]);
  const finishedJobCount = useMemo(() => jobs.filter(isJobFinished).length, [jobs]);

  // Keep counts & library status fresh when jobs run while viewing another tab.
  useEffect(() => {
    if (activeJobCount === 0) return;
    const timer = window.setInterval(() => {
      void load({ silent: true });
    }, 5000);
    return () => window.clearInterval(timer);
  }, [activeJobCount, activeView, load]);

  const performSearch = useCallback(async () => {
    const trimmed = query.trim();
    if (!trimmed) return;
    setSearching(true);
    setNotice(null);
    try {
      const data = await api.search(trimmed);
      setResults(data);
      setHasSearched(true);
      setSelected(null);
    } catch (cause) {
      showNotice(
        "error",
        cause instanceof Error ? cause.message : "Search failed",
        "Retry search",
        () => void performSearch(),
      );
    } finally {
      setSearching(false);
    }
  }, [query, showNotice]);

  async function handleSearchSubmit(event: FormEvent) {
    event.preventDefault();
    await performSearch();
  }

  async function handleSelectResult(result: SearchResult) {
    setSelectingId(result.video_id);
    setNotice(null);
    try {
      const recording = await api.createRecording(result);
      setSelected(recording);
      setAllowDownload(false);
      setRecordings((current) => [
        recording,
        ...current.filter((item) => item.id !== recording.id),
      ]);
    } catch (cause) {
      showNotice("error", cause instanceof Error ? cause.message : "Could not save recording");
    } finally {
      setSelectingId(null);
    }
  }

  async function handleProcessSelected() {
    if (!selected) return;
    setProcessing(true);
    setNotice(null);
    try {
      const job = await api.processRecording(selected.id, allowDownload);
      setJobs((current) => [job, ...current.filter((item) => item.id !== job.id)]);
      const title = selected.title;
      setSelected(null);
      setAllowDownload(false);
      showNotice("info", `Started processing "${title}".`, "View queue", () => navigate("queue"));
      navigate("queue");
    } catch (cause) {
      showNotice(
        "error",
        cause instanceof Error ? cause.message : "Could not start processing",
        "Retry",
        () => void handleProcessSelected(),
      );
    } finally {
      setProcessing(false);
    }
  }

  async function handleCancelJob(jobId: number) {
    try {
      const updated = await api.cancelJob(jobId);
      setJobs((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      showNotice("info", `Job #${jobId} cancelled.`);
    } catch (cause) {
      showNotice("error", cause instanceof Error ? cause.message : "Could not cancel this job");
    }
  }

  async function handleRetryJob(jobId: number) {
    try {
      const updated = await api.retryJob(jobId);
      completedNotified.current.delete(jobId);
      setJobs((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      showNotice("info", `Job #${jobId} queued for retry.`);
    } catch (cause) {
      showNotice("error", cause instanceof Error ? cause.message : "Could not retry this job");
    }
  }

  async function handleClearFinished() {
    setClearingJobs(true);
    try {
      const result = await api.clearFinishedJobs();
      await load({ silent: true });
      showNotice(
        "success",
        `Cleared ${result.cleared} finished ${result.cleared === 1 ? "job" : "jobs"}.`,
      );
    } catch (cause) {
      showNotice("error", cause instanceof Error ? cause.message : "Could not clear finished jobs");
    } finally {
      setClearingJobs(false);
    }
  }

  async function handleDeleteRecording(recording: Recording) {
    setDeletingRecordingId(recording.id);
    try {
      await api.deleteRecording(recording.id);
      setRecordings((current) => current.filter((item) => item.id !== recording.id));
      setJobs((current) => current.filter((job) => job.recording_id !== recording.id));
      setSelected((current) => (current?.id === recording.id ? null : current));
      player.remove(recording.id);
      showNotice("success", `Deleted "${recording.title}".`);
    } catch (cause) {
      showNotice("error", cause instanceof Error ? cause.message : "Could not delete recording");
    } finally {
      setDeletingRecordingId(null);
    }
  }

  const handleOpenStudio = useCallback(
    (recording: Recording) => {
      player.now(entry(recordings.find((r) => r.id === recording.id) ?? recording));
      navigate("library");
    },
    [navigate, player, recordings],
  );

  const handlePrepareFromLibrary = useCallback(
    (recording: Recording) => {
      setSelected(recording);
      setAllowDownload(false);
      navigate("discover");
    },
    [navigate],
  );

  const handleJobCompleted = useCallback(
    (completedJob: ProcessingJob) => {
      if (completedNotified.current.has(completedJob.id)) return;
      completedNotified.current.add(completedJob.id);
      void load({ silent: true });
      if (completedJob.recording_id !== null) {
        const rec = recordings.find((item) => item.id === completedJob.recording_id);
        showNotice(
          "success",
          rec ? `"${rec.title}" is ready to sing.` : `Job #${completedJob.id} completed.`,
          rec ? "Open in Studio" : "Open Library",
          () => {
            if (rec) handleOpenStudio(rec);
            else navigate("library");
          },
        );
      }
    },
    [load, recordings, showNotice, handleOpenStudio, navigate],
  );

  const meta = VIEW_META[activeView];

  return (
    <div
      className={player.recording && activeView !== "library" ? "app-shell with-mini" : "app-shell"}
    >
      <Sidebar
        activeView={activeView}
        onNavigate={navigate}
        health={health}
        upcoming={player.session.queue.length}
        libraryCount={recordings.length}
        activeJobCount={activeJobCount}
      />

      <div className="workspace">
        <header className="topbar">
          <div className="topbar-title">
            <h1>{meta.title}</h1>
            <p>{meta.subtitle}</p>
          </div>

          <div className="topbar-actions">
            {activeJobCount > 0 && activeView !== "queue" && (
              <button
                type="button"
                className="pill pill-blue pill-btn"
                onClick={() => navigate("queue")}
              >
                <span className="pulse-dot" aria-hidden="true" />
                <span>
                  {activeJobCount} {activeJobCount === 1 ? "job" : "jobs"} running
                </span>
              </button>
            )}
            <button
              type="button"
              className="icon-btn"
              aria-label="Refresh workspace data"
              title="Refresh"
              disabled={refreshing}
              onClick={() => void load()}
            >
              <RefreshIcon size={16} className={refreshing ? "spin" : undefined} />
            </button>
          </div>
        </header>

        <main className="main-content">
          {player.failure && (
            <div role="alert" className="notice notice-error">
              {player.failure}{" "}
              <button className="inline-link" onClick={player.retry}>
                Retry
              </button>
            </div>
          )}
          {notice && (
            <div
              className={`notice notice-${notice.tone}`}
              role={notice.tone === "error" ? "alert" : "status"}
            >
              {notice.tone === "success" ? <CheckIcon size={16} /> : <AlertIcon size={16} />}
              <span className="notice-message">{notice.message}</span>
              <div className="notice-actions">
                {notice.actionLabel && notice.onAction && (
                  <button
                    type="button"
                    className="inline-link"
                    onClick={() => {
                      const action = notice.onAction;
                      setNotice(null);
                      action?.();
                    }}
                  >
                    {notice.actionLabel}
                  </button>
                )}
                <button
                  type="button"
                  className="icon-btn icon-btn-xs"
                  aria-label="Dismiss notification"
                  onClick={() => setNotice(null)}
                >
                  <XIcon size={14} />
                </button>
              </div>
            </div>
          )}

          {activeView === "discover" && (
            <SearchView
              pause={player.pause}
              query={query}
              onQueryChange={setQuery}
              onSearch={handleSearchSubmit}
              searching={searching}
              hasSearched={hasSearched}
              results={results}
              recordings={recordings}
              jobs={jobs}
              selected={selected}
              selectingId={selectingId}
              allowDownload={allowDownload}
              processing={processing}
              onSelectResult={handleSelectResult}
              onAllowDownloadChange={setAllowDownload}
              onProcess={handleProcessSelected}
              onOpenStudio={handleOpenStudio}
              onClearSelection={() => setSelected(null)}
              onNavigate={navigate}
            />
          )}

          {activeView === "playback" && (
            <Setlist player={player} library={() => navigate("library")} />
          )}
          <div
            className={
              activeView === "library" && player.recording ? "library-layout" : "player-layout"
            }
          >
            <KaraokePlayer
              player={player}
              mini={activeView !== "library"}
              onLibrary={() => navigate("library")}
              onQueue={() => navigate("playback")}
              report={(msg) => showNotice("error", msg)}
            />
            {activeView === "library" && (
              <LibraryView
                recordings={recordings}
                jobs={jobs}
                loading={loading}
                activeRecordingId={player.recording?.id ?? null}
                player={player}
                deletingRecordingId={deletingRecordingId}
                onPrepareRecording={handlePrepareFromLibrary}
                onDeleteRecording={(recording) => void handleDeleteRecording(recording)}
                onGoDiscover={() => navigate("discover")}
                onGoQueue={() => navigate("queue")}
              />
            )}
          </div>
          {activeView === "queue" && (
            <QueueView
              jobs={jobs}
              recordings={recordings}
              loading={loading}
              clearing={clearingJobs}
              onCancel={handleCancelJob}
              onRetry={handleRetryJob}
              onClearFinished={handleClearFinished}
              onRefresh={() => void load()}
              onJobCompleted={handleJobCompleted}
              onOpenStudio={handleOpenStudio}
            />
          )}

          {activeView === "settings" && (
            <SettingsView
              finishedJobCount={finishedJobCount}
              recordingCount={recordings.length}
              activeJobCount={activeJobCount}
              onRefreshDashboard={() => load({ silent: true })}
              onAllRecordingsCleared={() => {
                setSelected(null);
                player.remove();
              }}
            />
          )}
        </main>
      </div>
    </div>
  );
}
