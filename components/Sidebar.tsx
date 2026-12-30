import {
  AudioLines,
  House,
  Compass,
  Library,
  ListMusic,
  Heart,
  History,
  Activity,
  Settings2,
  X,
  type LucideIcon,
} from "lucide-react";
import type { AppView } from "../types";

const links: [AppView, string, LucideIcon][] = [
  ["home", "Home", House],
  ["discover", "Discover", Compass],
  ["library", "Library", Library],
  ["favorites", "Favorites", Heart],
  ["playlists", "Playlists", ListMusic],
  ["history", "History", History],
  ["queue", "Processing", Activity],
  ["settings", "Settings", Settings2],
];
export default function Sidebar({
  view,
  go,
  count,
  online,
  close,
}: {
  view: AppView;
  go: (v: AppView) => void;
  count: number;
  online: boolean | null;
  close?: () => void;
}) {
  return (
    <div className="rail">
      <div className="brand">
        <AudioLines size={31} strokeWidth={2.6} />
        AIO Karaoke
        {close && (
          <button aria-label="Close navigation" className="icon-btn" onClick={close}>
            <X />
          </button>
        )}
      </div>
      <nav aria-label="Main">
        {links.map(([id, name, Icon], i) => (
          <div key={id}>
            {(i === 2 || i === 6) && (
              <div className="eyebrow">{i === 2 ? "Your music" : "Studio"}</div>
            )}
            <button aria-current={view === id ? "page" : undefined} onClick={() => go(id)}>
              <Icon size={19} />
              {name}
              {id === "queue" && count > 0 && <b>{count}</b>}
            </button>
          </div>
        ))}
      </nav>
      <div className="connection">
        <i className={online ? "connected" : ""} />
        {online === null ? "Connecting…" : online ? "Server connected" : "Server offline"}
      </div>
    </div>
  );
}
