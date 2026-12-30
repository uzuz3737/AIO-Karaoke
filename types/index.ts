export type JobStatus = "pending" | "running" | "completed" | "failed" | "cancelled";

export type AppView =
  | "home"
  | "stage"
  | "playlists"
  | "favorites"
  | "history"
  | "discover"
  | "library"
  | "playback"
  | "queue"
  | "settings";

export type QueueFilter = "all" | "active" | "finished";

export type LibraryFilter = "all" | "ready" | "unprocessed";

export type AudioMode = "full" | "instrumental" | "vocals";

export interface ProcessingJob {
  kind?: string;
  id: number;
  recording_id: number | null;
  current_stage: string;
  progress: number;
  started_at: string | null;
  metrics: {
    downloaded?: number;
    total?: number | null;
    speed?: number | null;
    engine?: string;
    device?: string;
    model?: string;
    chunk?: number;
    total_chunks?: number;
    eta_seconds?: number;
    inference_seconds?: number;
    percent?: number;
    phase: string;
  } | null;
  status: JobStatus;
  error_message: string | null;
  cancel_requested: boolean;
  created_at: string;
  updated_at: string;
}

export interface Health {
  status: string;
  database: string;
  storage: string;
  ffmpeg_available: boolean;
  ffprobe_available: boolean;
}

export interface SettingsData {
  engine: string;
  method: string;
  model_name: string;
  device: string;
  info: Record<string, string>;
}

export interface SearchResult {
  video_id: string;
  title: string;
  url: string;
  thumbnail_url: string | null;
  channel: string;
  duration: number | null;
}

export interface Recording {
  id: number;
  song_id: number;
  title: string;
  artist: string;
  source_url: string | null;
  duration: number | null;
  recording_type: string;
  local_audio_path: string | null;
  video_id: string | null;
  thumbnail_url: string | null;
  download_allowed: boolean;
  normalized_path: string | null;
  vocals_path: string | null;
  instrumental_path: string | null;
  sample_rate: number | null;
  channels: number | null;
  model_name: string | null;
  model_version: string | null;
  created_at: string;
}

export interface BannerNotice {
  id: number;
  tone: "error" | "success" | "info";
  message: string;
  actionLabel?: string;
  onAction?: () => void;
}
