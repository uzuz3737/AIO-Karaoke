import type { JobStatus, ProcessingJob, Recording } from "../types";

export const JOB_STATUS_LABELS: Record<JobStatus, string> = {
  pending: "Queued",
  running: "Processing",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
};

export const PIPELINE_STEPS = [
  { key: "validating_recording", label: "Validate" },
  { key: "acquiring_audio", label: "Acquire" },
  { key: "normalizing_audio", label: "Normalize" },
  { key: "separating_vocals", label: "Separate" },
  { key: "saving_results", label: "Save" },
] as const;

export function isJobActive(job: ProcessingJob): boolean {
  return job.status === "pending" || job.status === "running";
}

export function isJobFinished(job: ProcessingJob): boolean {
  return !isJobActive(job);
}

export function isRecordingReady(recording: Recording): boolean {
  return Boolean(
    recording.normalized_path &&
      recording.vocals_path &&
      recording.instrumental_path
  );
}

export function getPipelineStepIndex(stage: string, status: JobStatus): number {
  if (status === "completed") return PIPELINE_STEPS.length;
  const normalized = stage.toLowerCase();
  if (normalized === "waiting_for_model" || normalized === "loading_model" || normalized.startsWith("separating_vocals")) {
    return PIPELINE_STEPS.findIndex((step) => step.key === "separating_vocals");
  }
  const idx = PIPELINE_STEPS.findIndex((step) => normalized.startsWith(step.key));
  if (idx >= 0) return idx;
  if (normalized === "acquiring_video") {
    return PIPELINE_STEPS.findIndex((step) => step.key === "acquiring_audio");
  }
  if (normalized === "preparing") return 0;
  return -1;
}

export function formatStageLabel(value: string): string {
  if (!value) return "Queued";
  if (value === "waiting_for_asr") return "Waiting for transcription";
  if (value === "loading_asr") return "Loading speech model";
  if (value === "transcribing_lyrics") return "Transcribing vocal stem";
  if (value === "detecting_lyric_sections") return "Detecting lyric sections and languages";
  if (value === "retrying_whisper_on_cpu") return "Whisper GPU failed. Retrying on CPU";
  if (value === "preparing_alignment_model") return "Preparing the selected alignment model";
  if (value === "aligning_lyrics") return "Aligning lyrics to the vocal stem";
  if (value === "uploading_vocals") return "Uploading vocals to AudioShake";
  if (value === "waiting_for_audioshake") return "Waiting for AudioShake";
  if (value === "reading_audioshake_subtitles") return "Reading AudioShake subtitles";
  if (value === "acquiring_video") return "Downloading stage video";
  if (value === "loading_model") {
    return "Loading separation model (first run may download ~913 MB)…";
  }
  const match = value.match(/^([a-z_]+)\s*\((.+)\)$/i);
  if (match) {
    const base = match[1].replaceAll("_", " ");
    const titled = base.charAt(0).toUpperCase() + base.slice(1);
    const details = match[2]
      .split(",")
      .map((part) => {
        const trimmed = part.trim();
        return trimmed.charAt(0).toUpperCase() + trimmed.slice(1);
      })
      .join(" · ");
    return `${titled} · ${details}`;
  }
  const label = value.replaceAll("_", " ");
  return label.charAt(0).toUpperCase() + label.slice(1);
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return "0:00";
  const total = Math.floor(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const remaining = total % 60;
  if (hours > 0) {
    return `${hours}:${minutes.toString().padStart(2, "0")}:${remaining
      .toString()
      .padStart(2, "0")}`;
  }
  return `${minutes}:${remaining.toString().padStart(2, "0")}`;
}

export function formatRelativeTime(isoDate: string): string {
  const timestamp = Date.parse(isoDate);
  if (Number.isNaN(timestamp)) return "";
  const deltaSeconds = Math.max(0, Math.round((Date.now() - timestamp) / 1000));
  if (deltaSeconds < 10) return "Just now";
  if (deltaSeconds < 60) return `${deltaSeconds}s ago`;
  const deltaMinutes = Math.round(deltaSeconds / 60);
  if (deltaMinutes < 60) return `${deltaMinutes}m ago`;
  const deltaHours = Math.round(deltaMinutes / 60);
  if (deltaHours < 24) return `${deltaHours}h ago`;
  const deltaDays = Math.round(deltaHours / 24);
  return `${deltaDays}d ago`;
}

export function formatCompactVersion(raw: string | undefined): string {
  if (!raw) return "Unknown";
  if (raw === "not-installed") return "Not installed";
  // Condense verbose FFmpeg/FFprobe banner strings like "ffmpeg version 7.0.1-full_build..."
  const toolMatch = raw.match(/(?:ffmpeg|ffprobe)\s+version\s+([^\s]+)/i);
  if (toolMatch) return toolMatch[1];
  return raw.length > 32 ? `${raw.slice(0, 32)}…` : raw;
}

export function isYouTubeUrlInput(value: string): boolean {
  const trimmed = value.trim();
  return /^(https?:\/\/)?(www\.|m\.|music\.)?(youtube\.com|youtu\.be)\//i.test(
    trimmed
  );
}

export function formatAudioSpec(recording: Recording): string {
  const parts: string[] = [];
  if (recording.sample_rate) {
    parts.push(`${(recording.sample_rate / 1000).toFixed(1).replace(/\.0$/, "")} kHz`);
  }
  if (recording.channels) {
    parts.push(recording.channels === 2 ? "Stereo" : recording.channels === 1 ? "Mono" : `${recording.channels}ch`);
  }
  return parts.join(" · ");
}

export function canAddStageVideo(recording: Recording): boolean {
  return !!recording.source_url &&
    (!recording.local_audio_path || /\.audio\.\w+$/.test(recording.local_audio_path));
}
