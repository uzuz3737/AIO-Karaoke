import type { Health, ProcessingJob, Recording, SearchResult, SettingsData } from "../types";

export const API_URL = (
  process.env.NEXT_PUBLIC_API_URL ??
  (process.env.NODE_ENV === "development" ? "http://localhost:8000" : "")
).replace(/\/$/, "");

export const WS_URL = (
  API_URL || (typeof window === "undefined" ? "" : window.location.origin)
).replace(/^http/, "ws");

class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export async function requestJson<T>(
  path: string,
  init: RequestInit = {},
  fallbackMessage = "Request failed",
): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    cache: "no-store",
    ...init,
  });

  const payload = (await response.json().catch(() => null)) as T | { detail?: string } | null;

  if (!response.ok) {
    const detail =
      payload &&
      !Array.isArray(payload) &&
      typeof payload === "object" &&
      "detail" in payload &&
      typeof payload.detail === "string"
        ? payload.detail
        : fallbackMessage;
    throw new ApiError(detail, response.status);
  }

  return payload as T;
}

export const api = {
  getHealth: () => requestJson<Health>("/api/health", {}, "Backend is unavailable"),

  getJobs: () => requestJson<ProcessingJob[]>("/api/jobs", {}, "Could not load jobs"),

  getRecordings: () => requestJson<Recording[]>("/api/recordings", {}, "Could not load library"),

  search: (query: string) =>
    requestJson<SearchResult[]>(`/api/search?q=${encodeURIComponent(query)}`, {}, "Search failed"),

  createRecording: (result: SearchResult) =>
    requestJson<Recording>(
      "/api/recordings",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: result.title,
          artist: result.channel,
          source_url: result.url,
          duration: result.duration,
          thumbnail_url: result.thumbnail_url,
        }),
      },
      "Could not save recording",
    ),

  processRecording: (recordingId: number, allowDownload: boolean, downloadVideo = false) =>
    requestJson<ProcessingJob>(
      `/api/recordings/${recordingId}/process`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ allow_download: allowDownload, download_video: downloadVideo }),
      },
      "Could not start processing",
    ),

  cancelJob: (jobId: number) =>
    requestJson<ProcessingJob>(
      `/api/jobs/${jobId}/cancel`,
      { method: "POST" },
      "Could not cancel this job",
    ),

  retryJob: (jobId: number) =>
    requestJson<ProcessingJob>(
      `/api/jobs/${jobId}/retry`,
      { method: "POST" },
      "Could not retry this job",
    ),

  clearFinishedJobs: () =>
    requestJson<{ cleared: number }>(
      "/api/jobs/finished?confirm=true",
      { method: "DELETE" },
      "Could not clear finished jobs",
    ),

  deleteRecording: (recordingId: number) =>
    requestJson<{ deleted: number }>(
      `/api/recordings/${recordingId}?confirm=true`,
      { method: "DELETE" },
      "Could not delete recording",
    ),

  clearAllRecordings: () =>
    requestJson<{ cleared: number }>(
      "/api/recordings?confirm=true",
      { method: "DELETE" },
      "Could not delete recordings",
    ),

  getSettings: () => requestJson<SettingsData>("/api/settings", {}, "Could not load settings"),

  updateSettings: (modelName: string, device: string, engine: string, method: string) =>
    requestJson<{ model_name: string; device: string }>(
      "/api/settings",
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ model_name: modelName, device, engine, method }),
      },
      "Could not save settings",
    ),

  audioUrl: (recordingId: number, stem: "normalized" | "vocals" | "instrumental") =>
    `${API_URL}/api/recordings/${recordingId}/audio/${stem}`,

  videoUrl: (recordingId: number) => `${API_URL}/api/recordings/${recordingId}/video`,

  jobProgressWsUrl: (jobId: number) => `${WS_URL}/api/jobs/${jobId}/progress`,
};
