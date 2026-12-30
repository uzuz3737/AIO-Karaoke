import { useState } from "react";
import {
  ListPlus,
  MoreHorizontal,
  Play,
  Heart,
  AudioLines,
  ListStart,
  Music2,
  FolderPlus,
  Search,
} from "lucide-react";
import { entry, type Playback } from "../hooks/usePlayback";
import {
  canAddStageVideo,
  isJobActive,
  isRecordingReady,
  formatAudioSpec,
  formatDuration,
} from "../lib/format";
import type { AppView, Recording, ProcessingJob, LibraryFilter } from "../types";
import ConfirmButton from "./ConfirmButton";
import YouTubePreview from "./YouTubePreview";
import Modal from "./Modal";

export interface Collection {
  player: Playback;
  jobs: ProcessingJob[];
  go: (v: AppView) => void;
  editLyrics: (song: Recording) => void;
  prepare: (song: Recording, withVideo?: boolean) => void;
  deleting: number | null;
  remove: (song: Recording) => Promise<void>;
}

export function matches(r: Recording, q: string) {
  return (r.title + " " + r.artist + " " + (r.source_url ?? ""))
    .toLowerCase()
    .includes(q.trim().toLowerCase());
}

export function SongRows({ songs, collection }: { songs: Recording[]; collection: Collection }) {
  const { player: p, jobs, go, prepare, editLyrics, remove, deleting } = collection;
  const [item, setItem] = useState<Recording | null>(null);
  const selected = item && songs.find((s) => s.id === item.id);
  const active = new Set(jobs.filter(isJobActive).map((j) => j.recording_id));
  const busy = (r: Recording) => active.has(r.id);
  const favorites = p.session.favorites;
  const likedIds = new Map(favorites.map((e) => [e.id, e.created]));
  const liked = (r: Recording) => likedIds.get(r.id) === r.created_at;
  function favorite(r: Recording) {
    p.update({
      favorites: liked(r) ? favorites.filter((e) => e.id !== r.id) : [entry(r), ...favorites],
    });
  }
  return (
    <div className="tracks">
      {songs.map((r, i) => {
        const current = p.recording?.id === r.id;
        return (
          <div className={"track" + (current ? " current" : "")} key={r.id + "-" + i}>
            <div className="cover">
              {r.thumbnail_url ? (
                <img loading="lazy" alt="" src={r.thumbnail_url} />
              ) : (
                <Music2 size={20} />
              )}
            </div>
            <div className="song-copy">
              <strong title={r.title}>
                {current && <AudioLines size={14} />} {r.title}
              </strong>
              <span>
                {r.artist || "Unknown artist"}
                {r.duration ? " · " + formatDuration(r.duration) : ""}
              </span>
            </div>
            {isRecordingReady(r) ? (
              <>
                <button
                  className={"icon-btn like" + (liked(r) ? " liked" : "")}
                  disabled={!p.ready}
                  aria-label={"Favorite " + r.title}
                  aria-pressed={liked(r)}
                  onClick={() => favorite(r)}
                >
                  <Heart size={17} fill={liked(r) ? "currentColor" : "none"} />
                </button>
                <button
                  className="btn btn-secondary btn-sm enqueue"
                  title="Add to queue"
                  aria-label={"Add to queue · " + r.title}
                  disabled={!p.ready}
                  onClick={() => p.append([entry(r)])}
                >
                  <ListPlus size={16} />
                  <span>Add to queue</span>
                </button>
                <button
                  className="icon-btn start"
                  aria-label={"Play now · " + r.title}
                  title="Play now"
                  disabled={!p.ready}
                  onClick={() => p.now(entry(r))}
                >
                  <Play size={16} fill="currentColor" />
                </button>
              </>
            ) : busy(r) ? (
              <button className="btn btn-subtle btn-sm" onClick={() => go("queue")}>
                Processing
              </button>
            ) : (
              <button className="btn btn-secondary btn-sm" onClick={() => prepare(r)}>
                Prepare
              </button>
            )}
            <button
              className="icon-btn"
              aria-label={"More actions · " + r.title}
              onClick={() => setItem(r)}
            >
              <MoreHorizontal size={19} />
            </button>
          </div>
        );
      })}
      {selected && (
        <Modal title="Song options" close={() => setItem(null)}>
          <h3>{selected.title}</h3>
          <p>
            {[selected.artist, formatAudioSpec(selected), selected.model_name]
              .filter(Boolean)
              .join(" · ")}
          </p>
          <div className="options">
            {isRecordingReady(selected) && p.ready && (
              <>
                <button
                  onClick={() => {
                    p.now(entry(selected));
                    setItem(null);
                  }}
                >
                  <Play size={17} />
                  Play now
                </button>
                <button
                  onClick={() => {
                    p.append([entry(selected)], true);
                    setItem(null);
                  }}
                >
                  <ListStart size={17} />
                  Play next
                </button>
                <button
                  onClick={() => {
                    p.append([entry(selected)]);
                    setItem(null);
                  }}
                >
                  <ListPlus size={17} />
                  Add to queue
                </button>
                <button
                  onClick={() => {
                    favorite(selected);
                    setItem(null);
                  }}
                >
                  <Heart size={17} />
                  {liked(selected) ? "Remove from favorites" : "Add to favorites"}
                </button>
              </>
            )}
            {isRecordingReady(selected) && canAddStageVideo(selected) && (
              <button
                disabled={busy(selected)}
                onClick={() => {
                  setItem(null);
                  prepare(selected, true);
                }}
              >
                Download stage video (up to 1080p)
              </button>
            )}
            <button
              onClick={() => {
                setItem(null);
                editLyrics(selected);
              }}
            >
              Lyrics and subtitles
            </button>
            <YouTubePreview url={selected.source_url} title={selected.title} pause={p.pause} />
            <ConfirmButton
              label="Delete recording"
              variant="danger"
              busy={deleting === selected.id}
              disabled={busy(selected) || !p.ready}
              confirmLabel="Delete permanently?"
              onConfirm={async () => {
                await remove(selected);
                setItem(null);
              }}
            />
          </div>
        </Modal>
      )}
    </div>
  );
}

export default function LibraryView({
  songs,
  collection,
  filter,
  setFilter,
  importFile,
}: {
  songs: Recording[];
  collection: Collection;
  filter: LibraryFilter;
  setFilter: (f: LibraryFilter) => void;
  importFile: () => void;
}) {
  const [q, setQ] = useState("");
  const filtered = songs.filter(
    (r) => matches(r, q) && (filter === "all" || isRecordingReady(r) === (filter === "ready")),
  );
  return (
    <section>
      <div className="row-tools library-tools">
        <label className="local-search">
          <Search size={16} />
          <input
            placeholder="Filter library"
            aria-label="Filter library"
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </label>
        <button className="btn btn-secondary" onClick={importFile}>
          <FolderPlus size={16} />
          Import local file
        </button>
      </div>
      <div className="tabs">
        {(["all", "ready", "unprocessed"] as const).map((f, i) => (
          <button key={f} aria-pressed={f === filter} onClick={() => setFilter(f)}>
            {["All songs", "Ready to sing", "Needs preparation"][i]}
          </button>
        ))}
      </div>
      {filtered.length ? (
        <SongRows collection={collection} songs={filtered} />
      ) : (
        <div className="blank">
          <Music2 />
          <strong>{songs.length ? "No songs match this filter" : "Your library is empty"}</strong>
          <button className="btn btn-secondary" onClick={() => collection.go("discover")}>
            Find a song
          </button>
        </div>
      )}
    </section>
  );
}
