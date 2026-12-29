"use client";

import type { AppView, Health } from "../types";
import {
  BrandMarkIcon,
  LibraryIcon,
  QueueIcon,
  MusicIcon,
  SearchIcon,
  SettingsIcon,
} from "./Icons";

interface SidebarProps {
  activeView: AppView;
  onNavigate: (view: AppView) => void;
  health: Health | null;
  libraryCount: number;
  activeJobCount: number;
  upcoming: number;
}

const NAV_ITEMS: Array<{
  id: AppView;
  label: string;
  description: string;
  Icon: typeof SearchIcon;
}> = [
  { id: "discover", label: "Discover", description: "Search & import", Icon: SearchIcon },
  { id: "library", label: "Library", description: "Play & sing", Icon: LibraryIcon },
  { id: "playback", label: "Up next", description: "Queue & playlists", Icon: MusicIcon },
  { id: "queue", label: "Processing", description: "Live pipeline", Icon: QueueIcon },
  { id: "settings", label: "Settings", description: "Engine & system", Icon: SettingsIcon },
];

export default function Sidebar({
  activeView,
  onNavigate,
  health,
  libraryCount,
  activeJobCount,
  upcoming,
}: SidebarProps) {
  const ffmpegReady = Boolean(health?.ffmpeg_available && health?.ffprobe_available);

  return (
    <aside className="sidebar" aria-label="Workspace sidebar">
      <div className="sidebar-brand">
        <div className="brand-mark" aria-hidden="true">
          <BrandMarkIcon size={20} />
        </div>
        <div className="brand-copy">
          <strong>AIO Karaoke</strong>
          <span>Local Studio</span>
        </div>
      </div>

      <nav className="sidebar-nav" aria-label="Main navigation">
        {NAV_ITEMS.map(({ id, label, Icon }) => {
          const isActive = activeView === id;
          const badge =
            id === "playback" && upcoming
              ? upcoming
              : id === "library" && libraryCount > 0
                ? libraryCount
                : id === "queue" && activeJobCount > 0
                  ? activeJobCount
                  : null;

          return (
            <button
              key={id}
              type="button"
              className={isActive ? "nav-item active" : "nav-item"}
              aria-current={isActive ? "page" : undefined}
              onClick={() => onNavigate(id)}
            >
              <Icon size={18} className="nav-icon" />
              <span className="nav-label">{label}</span>
              {badge !== null && (
                <span
                  className={
                    id === "queue" && activeJobCount > 0 ? "nav-badge nav-badge-live" : "nav-badge"
                  }
                >
                  {badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      <div className="sidebar-footer">
        <div className="system-status">
          <span
            className={
              health
                ? ffmpegReady
                  ? "status-dot online"
                  : "status-dot warn"
                : "status-dot offline"
            }
          />
          <div className="system-status-copy">
            <strong>{health ? "Engine online" : "Backend offline"}</strong>
            <span>
              {health
                ? ffmpegReady
                  ? "FFmpeg & FFprobe ready"
                  : "FFmpeg tools missing"
                : "Waiting for server"}
            </span>
          </div>
        </div>
      </div>
    </aside>
  );
}
