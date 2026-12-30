"use client";

import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, requestJson } from "../lib/api";
import ComponentsSetup, { type SetupStatus } from "./ComponentsSetup";
import { isJobActive, isJobFinished, isRecordingReady } from "../lib/format";
import type {
  AppView,
  LibraryFilter,
  BannerNotice,
  Health,
  ProcessingJob,
  Recording,
  SearchResult,
} from "../types";
import { AlertIcon, CheckIcon, RefreshIcon, XIcon } from "./Icons";
import LibraryView, { SongRows, matches, type Collection } from "./LibraryView";
import QueueView from "./QueueView";
import SearchView from "./SearchView";
import SettingsView from "./SettingsView";
import { entry, usePlayback } from "../hooks/usePlayback";
import Setlist from "./Setlist";
import KaraokePlayer from "./KaraokePlayer";
import LyricsEditor from "./LyricsEditor";
import Sidebar from "./Sidebar";

import Modal from "./Modal";
import ImportLocal from "./ImportLocal";
import Home from "./Home";
import SelectionBar from "./SelectionBar";
import { Search, Keyboard, Menu, ListMusic, X, ArrowRight } from "lucide-react";

const titles: Record<AppView, string> = {
  home: "Home",
  discover: "Discover",
  library: "Library",
  playback: "Up next",
  favorites: "Favorites",
  history: "History",
  stage: "Stage",
  playlists: "Playlists",
  queue: "Processing",
  settings: "Settings",
};
function readViewFromHash(): AppView {
  const hash = location.hash.slice(1).toLowerCase();
  if (hash === "search") return "discover";
  return Object.hasOwn(titles, hash) ? (hash as AppView) : "home";
}

export default function Dashboard() {
  const [activeView, setActiveView] = useState<AppView>("home");
  const [jobs, setJobs] = useState<ProcessingJob[]>([]);
  const [recordings, setRecordings] = useState<Recording[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [submitted, setSubmitted] = useState("");
  const [filter, setFilter] = useState<LibraryFilter>("all");
  const [help, setHelp] = useState(false);
  const [firstSetup, setFirstSetup] = useState(false);
  const [importing, setImporting] = useState(false);
  const [dock, setDock] = useState(false);
  const menu = useRef<HTMLDialogElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const searchId = useRef(0);
  const [processError, setProcessError] = useState("");

  const [searching, setSearching] = useState(false);

  const [lyricsRecording, setLyricsRecording] = useState<Recording | null>(null);
  const [lyricsRevision, setLyricsRevision] = useState(0);
  const lyricsChanged = () => setLyricsRevision((revision) => revision + 1);
  const [selected, setSelected] = useState<Recording | null>(null);
  const [selectingId, setSelectingId] = useState<string | null>(null);
  const [allowDownload, setAllowDownload] = useState(false);
  const [downloadVideo, setDownloadVideo] = useState(false);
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
  const previousView = useRef<AppView>("library");
  useEffect(() => {
    if (activeView !== "stage") previousView.current = activeView;
  }, [activeView]);
  const navigate = useCallback((view: AppView) => {
    menu.current?.close();
    if (view === "library") setFilter("all");
    setActiveView(view);
    window.scrollTo(0, 0);
    if (typeof window !== "undefined") {
      if (location.hash !== "#" + view) window.history.pushState(null, "", `#${view}`);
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

  useEffect(() => {
    const controller = new AbortController();
    requestJson<SetupStatus>("/api/components", { signal: controller.signal })
      .then(({ initialized }) => {
        if (!initialized && !controller.signal.aborted) setFirstSetup(true);
      })
      .catch(() => {});
    return () => controller.abort();
  }, []);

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
    navigate("discover");
    const id = ++searchId.current;
    setSearching(true);
    setNotice(null);
    try {
      const data = await api.search(trimmed);
      if (id !== searchId.current) return;
      setResults(data);
      setSubmitted(trimmed);
    } catch (cause) {
      if (id !== searchId.current) return;
      showNotice(
        "error",
        cause instanceof Error ? cause.message : "Search failed",
        "Retry search",
        () => void performSearch(),
      );
    } finally {
      if (id === searchId.current) setSearching(false);
    }
  }, [query, showNotice, navigate]);

  async function handleSearchSubmit(event: FormEvent) {
    event.preventDefault();
    await performSearch();
  }

  async function handleSelectResult(result: SearchResult) {
    setSelectingId(result.video_id);
    setNotice(null);
    try {
      const recording = await api.createRecording(result);
      prepare(recording);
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
    setProcessError("");
    setProcessing(true);
    setNotice(null);
    try {
      const job = await api.processRecording(selected.id, allowDownload, downloadVideo);
      setJobs((current) => [job, ...current.filter((item) => item.id !== job.id)]);
      const title = selected.title;
      setSelected(null);
      setAllowDownload(false);
      showNotice("info", `Started processing "${title}".`, "View processing", () =>
        navigate("queue"),
      );
    } catch (cause) {
      setProcessError(cause instanceof Error ? cause.message : "Could not start processing");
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
      player.now(entry(recording));
      setSelected(null);
    },
    [player],
  );
  function prepare(r: Recording, withVideo = false) {
    setDownloadVideo(withVideo);
    setSelected(r);
    setAllowDownload(false);
    setProcessError("");
  }
  const handleJobCompleted = useCallback(
    (completedJob: ProcessingJob) => {
      if (completedNotified.current.has(completedJob.id)) return;
      completedNotified.current.add(completedJob.id);
      void load({ silent: true });
      if (completedJob.kind === "transcription") {
        setLyricsRevision((revision) => revision + 1);
        showNotice("success", "Transcription ready. Review it under Lyrics and subtitles.");
        return;
      }
      if (completedJob.recording_id !== null) {
        const rec = recordings.find((item) => item.id === completedJob.recording_id);
        showNotice(
          "success",
          rec ? `"${rec.title}" is ready to sing.` : `Job #${completedJob.id} completed.`,
          "Open Library",
          () => {
            navigate("library");
          },
        );
      }
    },
    [load, recordings, showNotice, navigate],
  );

  const seen = useRef(new Set<number>());
  useEffect(() => {
    for (const job of jobs)
      if (seen.current.has(job.id)) {
        if (job.status === "completed") handleJobCompleted(job);
        if (job.status === "failed")
          showNotice(
            "error",
            job.kind === "transcription"
              ? "Lyrics transcription failed."
              : "Song preparation failed.",
            "View processing",
            () => navigate("queue"),
          );
      }
    seen.current = new Set(jobs.filter(isJobActive).map((j) => j.id));
  }, [jobs, handleJobCompleted, navigate, showNotice]);
  useEffect(() => {
    if (!notice || notice.tone === "error") return;
    const timer = setTimeout(() => setNotice(null), 5500);
    return () => clearTimeout(timer);
  }, [notice]);
  const find = useCallback(() => {
    navigate("discover");
    search.current?.focus();
    search.current?.select();
  }, [navigate]);
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (document.querySelector("dialog[open]")) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        find();
      }
      if (
        e.key === "?" &&
        !(e.target as HTMLElement).closest("input,textarea,select,[contenteditable]")
      )
        setHelp(true);
      if (e.key === "Escape") setDock(false);
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [find]);
  const goQueue = () => {
    if (matchMedia("(max-width: 1050px)").matches || activeView === "playback") {
      navigate(activeView === "playback" ? "home" : "playback");
      return;
    }
    setDock((d) => !d);
  };
  const showDock = dock && activeView !== "playback";
  const sidebar = {
    go: navigate,
    view: activeView,
    count: activeJobCount,
    online: loading ? null : !!health,
  };
  const collection: Collection = {
    player,
    go: navigate,
    jobs,
    prepare,
    editLyrics: setLyricsRecording,
    deleting: deletingRecordingId,
    remove: handleDeleteRecording,
  };
  const ready = recordings.filter(isRecordingReady);
  const recent = [
    ...new Set(
      [...player.session.history, player.session.current]
        .reverse()
        .flatMap((e) => player.find(e) ?? []),
    ),
  ];
  const favorites = player.session.favorites.flatMap((e) => player.find(e) ?? []);
  const local = query.trim() ? recordings.filter((r) => matches(r, query)) : [];
  const importFile = () => setImporting(true);
  const setlist = <Setlist player={player} library={() => navigate("library")} />;
  const list = activeView === "favorites" ? favorites : recent;
  const stage = activeView === "stage" && !!player.recording;
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Sidebar {...sidebar} />
      </aside>
      <dialog className="drawer" aria-label="Navigation" ref={menu}>
        <Sidebar {...sidebar} close={() => menu.current?.close()} />
      </dialog>
      <header className="topbar">
        <button
          className="icon-btn hamburger"
          aria-label="Open navigation"
          onClick={() => menu.current?.showModal()}
        >
          <Menu size={21} />
        </button>
        <form role="search" onSubmit={handleSearchSubmit}>
          <Search size={19} />
          <input
            ref={search}
            value={query}
            aria-label="Search library or YouTube"
            placeholder="Search songs or paste a link"
            onChange={(e) => {
              setQuery(e.target.value);
              navigate("discover");
              searchId.current++;
              setSearching(false);
            }}
          />
          {query ? (
            <>
              <button
                className="icon-btn"
                type="button"
                aria-label="Clear search"
                onClick={() => {
                  setQuery("");
                  setSubmitted("");
                  searchId.current++;
                  setSearching(false);
                  search.current?.focus();
                }}
              >
                <X size={15} />
              </button>
              <button
                className="icon-btn"
                aria-label="Search YouTube"
                disabled={searching || !query.trim()}
              >
                <ArrowRight size={18} />
              </button>
            </>
          ) : (
            <kbd onClick={find}>Ctrl K</kbd>
          )}
        </form>
        <button
          className="icon-btn utility"
          aria-label="Refresh workspace data"
          title="Refresh"
          disabled={refreshing}
          onClick={() => void load()}
        >
          <RefreshIcon size={17} className={refreshing ? "spin" : undefined} />
        </button>
        <button
          className="icon-btn utility"
          aria-label="Keyboard shortcuts"
          title="Keyboard shortcuts"
          onClick={() => setHelp(true)}
        >
          <Keyboard size={19} />
        </button>
        <button
          className="queue-toggle"
          onClick={goQueue}
          aria-pressed={showDock || activeView === "playback"}
        >
          <ListMusic size={18} />
          <span>Up next</span> <b>{player.session.queue.length}</b>
        </button>
      </header>
      <div className={"workspace" + (showDock ? " docked" : "")}>
        <main className="main-content">
          <div className="notifications">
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
          </div>
          {activeView !== "home" && (
            <h1
              className={
                activeView === "playback" || activeView === "queue" ? "sr-only" : "page-title"
              }
            >
              {titles[activeView]}
            </h1>
          )}
          {activeView === "home" && (
            <Home
              {...{ collection, ready, recent, favorites, find, importFile }}
              openReady={() => {
                navigate("library");
                setFilter("ready");
              }}
            />
          )}
          {activeView === "discover" && (
            <SearchView
              {...{ collection, recordings, query, results, submitted, searching, local }}
              select={handleSelectResult}
              selecting={selectingId}
              submit={performSearch}
            />
          )}
          {activeView === "library" &&
            (loading ? (
              <p>Loading songs…</p>
            ) : (
              <LibraryView songs={recordings} {...{ collection, filter, setFilter, importFile }} />
            ))}
          {(activeView === "favorites" || activeView === "history") &&
            (list.length ? (
              <SongRows songs={list} collection={collection} />
            ) : (
              <div className="blank">
                <strong>
                  {activeView === "favorites"
                    ? "Tap the heart on a song to save it here."
                    : "Your recent songs will appear here."}
                </strong>
                <button className="btn btn-secondary" onClick={() => navigate("library")}>
                  Open library
                </button>
              </div>
            ))}
          {activeView === "playback" && setlist}
          {activeView === "playlists" && (
            <Setlist player={player} lists library={() => navigate("library")} />
          )}
          {activeView === "stage" && !stage && (
            <button className="btn btn-primary" onClick={() => navigate("library")}>
              Choose a song
            </button>
          )}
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
              player={player}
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

          <KaraokePlayer
            player={player}
            mini={!stage}
            editLyrics={setLyricsRecording}
            lyricsRevision={lyricsRevision}
            onToggleStage={() => navigate(stage ? previousView.current : "stage")}
            onQueue={goQueue}
            report={(msg) => showNotice("error", msg)}
          />
        </main>
        {showDock && (
          <aside className="dock" aria-label="Playback queue">
            {setlist}
            <button className="btn btn-ghost" onClick={() => navigate("playlists")}>
              Save as playlist
            </button>
          </aside>
        )}
      </div>
      {firstSetup && (
        <ComponentsSetup
          firstRun
          done={() => {
            setFirstSetup(false);
            void load({ silent: true });
          }}
          onChange={() => void load({ silent: true })}
        />
      )}
      {help && (
        <Modal title="Keyboard shortcuts" close={() => setHelp(false)}>
          {[
            ["Ctrl / ⌘ K", "Search"],
            ["Space", "Play or pause"],
            ["M", "Karaoke or original"],
            ["C", "Show or hide subtitles"],
            ["F", "Fullscreen"],
            ["?", "Keyboard shortcuts"],
          ].map(([key, action]) => (
            <p className="shortcut" key={key}>
              {action}
              <kbd>{key}</kbd>
            </p>
          ))}
        </Modal>
      )}
      {importing && (
        <ImportLocal
          close={() => setImporting(false)}
          done={(r) => {
            setImporting(false);
            setRecordings((old) => [r, ...old.filter((s) => s.id !== r.id)]);
            prepare(r);
          }}
        />
      )}
      {lyricsRecording && (
        <LyricsEditor
          key={lyricsRecording.id}
          recording={lyricsRecording}
          close={() => setLyricsRecording(null)}
          changed={lyricsChanged}
          jobQueued={(job) => {
            setJobs((current) => [job, ...current.filter((item) => item.id !== job.id)]);
            setLyricsRecording(null);
            showNotice("info", "Lyrics transcription queued.", "View processing", () =>
              navigate("queue"),
            );
          }}
        />
      )}
      {selected && (
        <Modal
          title={
            isRecordingReady(selected) && downloadVideo ? "Download stage video" : "Prepare song"
          }
          close={() => {
            if (!processing) {
              setSelected(null);
              setProcessError("");
            }
          }}
        >
          <SelectionBar
            recording={selected}
            allowDownload={allowDownload}
            downloadVideo={downloadVideo}
            onDownloadVideoChange={(enabled) => {
              setDownloadVideo(enabled);
              setAllowDownload(false);
            }}
            processing={processing}
            hasActiveJob={jobs.some((j) => j.recording_id === selected.id && isJobActive(j))}
            onAllowDownloadChange={setAllowDownload}
            onProcess={handleProcessSelected}
            onOpenStudio={handleOpenStudio}
            onViewQueue={() => {
              setSelected(null);
              navigate("queue");
            }}
          />
          {processError && <p role="alert">{processError}</p>}
        </Modal>
      )}
    </div>
  );
}
