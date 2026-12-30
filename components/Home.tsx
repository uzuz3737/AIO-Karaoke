import {
  AudioLines,
  ChevronRight,
  FolderPlus,
  Heart,
  ListMusic,
  Mic2,
  Search,
  Disc3,
  type LucideIcon,
} from "lucide-react";
import { SongRows, type Collection } from "./LibraryView";
import type { Recording } from "../types";

export default function Home({
  collection,
  ready,
  favorites,
  recent,
  find,
  openReady,
  importFile,
}: {
  collection: Collection;
  ready: Recording[];
  favorites: Recording[];
  recent: Recording[];
  find: () => void;
  openReady: () => void;
  importFile: () => void;
}) {
  const { player: p, go } = collection;
  const r = p.recording;
  const shortcuts: [string, LucideIcon, number, string, () => void][] = [
    ["Ready to sing", Mic2, ready.length, "song", openReady],
    ["Favorites", Heart, favorites.length, "song", () => go("favorites")],
    ["Playlists", ListMusic, p.session.playlists.length, "playlist", () => go("playlists")],
  ];
  const sections: [string, Recording[], () => void][] = [
    ["Recently played", recent, () => go("history")],
    ["Recently added", ready, openReady],
    ["Favorites", favorites, () => go("favorites")],
  ];
  return (
    <div className="home">
      <div className="hero">
        <div className="eyebrow">
          <AudioLines size={18} />
          {r ? (p.playing ? "Now playing" : "Continue session") : "Karaoke studio"}
        </div>
        <h1 title={r?.title}>{r?.title ?? "Ready to sing?"}</h1>
        <p>
          {r
            ? [p.session.current?.singer, r.artist, p.next ? "Next · " + p.next.title : ""]
                .filter(Boolean)
                .join("  /  ")
            : "Find a song and make it your own."}
        </p>
        <div className="row-tools">
          {r ? (
            <button
              className="btn btn-primary"
              onClick={() => {
                if (!p.playing) p.toggle();
                go("stage");
              }}
            >
              <Mic2 size={17} />
              {p.playing ? "Open stage" : "Resume"}
            </button>
          ) : (
            <button className="btn btn-primary" onClick={find}>
              <Search size={17} />
              Find a song
            </button>
          )}
          <button className="btn btn-secondary" onClick={r ? find : importFile}>
            {r ? <Search size={17} /> : <FolderPlus size={17} />}
            {r ? "Find a song" : "Import local file"}
          </button>
        </div>
      </div>
      <section>
        <h2>Quick access</h2>
        <div className="shortcuts">
          {shortcuts.map(([title, Icon, n, noun, open]) => (
            <button key={title} onClick={open}>
              <i>
                <Icon size={22} />
              </i>
              <span>
                <strong>{title}</strong>
                <small>
                  {n} {noun}
                  {n === 1 ? "" : "s"}
                </small>
              </span>
              <ChevronRight size={18} />
            </button>
          ))}
        </div>
      </section>
      {sections.map(([title, songs, more], i) =>
        songs.length ? (
          <section key={title}>
            <div className="section-head">
              <h2>{title}</h2>
              <button className="inline-link" onClick={more}>
                View all
              </button>
            </div>
            <SongRows collection={collection} songs={songs.slice(0, 4)} />
          </section>
        ) : i === 0 ? (
          <section key={title}>
            <h2>{title}</h2>
            <div className="first-song">
              <Disc3 size={36} />
              <div>
                <strong>No songs played yet</strong>
                <p>Songs you play will appear here.</p>
              </div>
            </div>
          </section>
        ) : null,
      )}
    </div>
  );
}
