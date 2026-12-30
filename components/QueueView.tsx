"use client";

import { requestJson } from "../lib/api";
import { useEffect, useMemo, useState } from "react";
import { useJobProgress } from "../hooks/useJobProgress";
import {
  JOB_STATUS_LABELS,
  PIPELINE_STEPS,
  formatRelativeTime,
  formatDuration,
  formatStageLabel,
  getPipelineStepIndex,
  isJobActive,
  isJobFinished,
  isRecordingReady,
} from "../lib/format";
import type { ProcessingJob, QueueFilter, Recording } from "../types";
import ConfirmButton from "./ConfirmButton";
import { AlertIcon, CheckIcon, PlayIcon, QueueIcon, RefreshIcon } from "./Icons";

interface QueueViewProps {
  jobs: ProcessingJob[];
  recordings: Recording[];
  loading: boolean;
  clearing: boolean;
  onCancel: (id: number) => void;
  onRetry: (id: number) => void;
  onClearFinished: () => void;
  onRefresh: () => void;
  onJobCompleted: (job: ProcessingJob) => void;
  onOpenStudio: (recording: Recording) => void;
}

export default function QueueView({
  jobs,
  recordings,
  loading,
  clearing,
  onCancel,
  onRetry,
  onClearFinished,
  onRefresh,
  onJobCompleted,
  onOpenStudio,
}: QueueViewProps) {
  const [filter, setFilter] = useState<QueueFilter>("all");

  const activeCount = useMemo(() => jobs.filter(isJobActive).length, [jobs]);
  const finishedCount = useMemo(() => jobs.filter(isJobFinished).length, [jobs]);

  const filteredJobs = useMemo(() => {
    if (filter === "active") return jobs.filter(isJobActive);
    if (filter === "finished") return jobs.filter(isJobFinished);
    return jobs;
  }, [jobs, filter]);

  return (
    <section className="panel" aria-label="Processing queue">
      <div className="panel-header">
        <div>
          <h2>Processing queue</h2>
          <p className="panel-subtitle">
            {activeCount} active · {jobs.filter((j) => j.status === "completed").length} completed ·{" "}
            {jobs.filter((j) => j.status === "failed").length} failed ·{" "}
            {jobs.filter((j) => j.status === "cancelled").length} cancelled
          </p>
        </div>

        <div className="panel-actions">
          <button type="button" className="btn btn-ghost btn-sm" onClick={onRefresh}>
            <RefreshIcon size={14} />
            <span>Refresh</span>
          </button>
          <ConfirmButton
            label="Clear finished"
            confirmLabel="Clear all finished?"
            busyLabel="Clearing…"
            busy={clearing}
            disabled={finishedCount === 0}
            onConfirm={onClearFinished}
          />
        </div>
      </div>

      <details>
        <summary>System resources</summary>
        <Resources />
      </details>
      <div className="filter-pills" role="tablist" aria-label="Filter jobs">
        {(
          [
            { id: "all", label: "All", count: jobs.length },
            { id: "active", label: "Active", count: activeCount },
            { id: "finished", label: "Finished", count: finishedCount },
          ] as const
        ).map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={filter === tab.id}
            className={filter === tab.id ? "filter-pill active" : "filter-pill"}
            onClick={() => setFilter(tab.id)}
          >
            <span>{tab.label}</span>
            <span className="filter-count mono">{tab.count}</span>
          </button>
        ))}
      </div>

      {loading ? (
        <div className="empty-state" role="status">
          <span className="spinner spinner-lg" aria-hidden="true" />
          <h3>Loading queue…</h3>
        </div>
      ) : filteredJobs.length === 0 ? (
        <div className="empty-state">
          <div className="empty-icon">
            <QueueIcon size={24} />
          </div>
          <h3>
            {jobs.length === 0
              ? "No processing jobs yet"
              : filter === "active"
                ? "Nothing actively processing"
                : "No finished jobs"}
          </h3>
          <p>
            {jobs.length === 0
              ? "Select a recording from Discover or Library to start vocal separation."
              : "Switch filters to inspect other jobs in your queue."}
          </p>
        </div>
      ) : (
        <div className="job-list">
          {filteredJobs.map((job) => (
            <JobCard
              key={job.id}
              job={job}
              recording={recordings.find((item) => item.id === job.recording_id)}
              onCancel={onCancel}
              onRetry={onRetry}
              onRefresh={onRefresh}
              onCompleted={onJobCompleted}
              onOpenStudio={onOpenStudio}
            />
          ))}
        </div>
      )}
    </section>
  );
}

function JobCard({
  job,
  recording,
  onCancel,
  onRetry,
  onRefresh,
  onCompleted,
  onOpenStudio,
}: {
  job: ProcessingJob;
  recording?: Recording;
  onCancel: (id: number) => void;
  onRetry: (id: number) => void;
  onRefresh: () => void;
  onCompleted: (job: ProcessingJob) => void;
  onOpenStudio: (recording: Recording) => void;
}) {
  const { job: current, socketState } = useJobProgress(job, onCompleted);
  const active = isJobActive(current);
  const stepIndex = getPipelineStepIndex(current.current_stage, current.status);
  const m = current.metrics;
  const separating =
    current.status === "running" && current.current_stage.startsWith("separating_vocals");
  const transcription = current.kind === "transcription";
  const loadingAsr = current.status === "running" && current.current_stage === "loading_asr";
  const unknown = (separating && m?.percent == null) || loadingAsr;
  const readyRecording =
    current.status === "completed" && recording && isRecordingReady(recording) ? recording : null;

  return (
    <article className={`job-card status-${current.status}`}>
      <div className="job-card-top">
        <div className="job-card-heading">
          <div className="job-title-row">
            <strong>
              {recording?.title ?? `Local job #${current.id}`}
              {transcription ? " · Lyrics" : ""}
            </strong>
            <span className={`pill pill-status-${current.status}`}>
              {JOB_STATUS_LABELS[current.status] ?? formatStageLabel(current.status)}
            </span>
          </div>
          <div className="job-subtitle">
            <span>{formatStageLabel(current.current_stage)}</span>
            <span aria-hidden="true">·</span>
            <span className="mono">#{current.id}</span>
            {current.updated_at && (
              <>
                <span aria-hidden="true">·</span>
                <span>{formatRelativeTime(current.updated_at)}</span>
              </>
            )}
          </div>
        </div>

        <span className="job-percent mono">{unknown ? "Working…" : current.progress + "%"}</span>
      </div>

      <div
        className="progress-track"
        role="progressbar"
        aria-label={unknown ? "Working" : `Job progress: ${current.progress}%`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={unknown ? undefined : current.progress}
      >
        <div
          className={`progress-fill ${unknown ? "indeterminate" : ""} status-${current.status}`}
          style={{ width: `${current.progress}%` }}
        />
      </div>

      {current.started_at && (
        <div className="metrics mono">
          <Elapsed start={current.started_at} stop={active ? undefined : current.updated_at} />
          {m?.phase === "download" && (
            <>
              <span>
                {((m.downloaded ?? 0) / 1048576).toFixed(1)}
                {m.total ? " / " + (m.total / 1048576).toFixed(1) : ""} MiB
              </span>
              {!!m.speed && <span>{(m.speed / 1048576).toFixed(2)} MiB/s</span>}
              {m.eta_seconds != null && (
                <span>Est. {formatDuration(m.eta_seconds)} left to download</span>
              )}
            </>
          )}
          {m?.engine && (
            <>
              <span>
                {m.engine === "uvr6" ? "UVR 6" : "MelBand"} · {m.model}
              </span>
              <span>Device · {m.device === "auto" ? "Auto (unreported)" : m.device}</span>
              {separating && m.percent != null && (
                <span>Separation · {Math.round(m.percent)}%</span>
              )}
              {separating && m.chunk != null && (
                <span>
                  Chunk {m.chunk}
                  {m.total_chunks ? " / ~" + m.total_chunks : ""}
                </span>
              )}
              {separating && m.eta_seconds != null && (
                <span>Est. {formatDuration(m.eta_seconds)} left in separation</span>
              )}
              {separating &&
                !!m.chunk &&
                !!m.total_chunks &&
                !!m.inference_seconds &&
                !!recording?.duration && (
                  <span>
                    ~
                    {(
                      (recording.duration * m.chunk) /
                      m.total_chunks /
                      m.inference_seconds
                    ).toFixed(1)}
                    × realtime
                  </span>
                )}
            </>
          )}
        </div>
      )}
      {current.recording_id !== null && !transcription && (
        <details>
          <summary>Processing stages</summary>
          <ol className="pipeline-stepper" aria-label="Pipeline stages">
            {PIPELINE_STEPS.map((step, index) => {
              const state =
                current.status === "completed" || index < stepIndex
                  ? "done"
                  : index === stepIndex
                    ? current.status === "failed"
                      ? "failed"
                      : current.status === "cancelled"
                        ? "cancelled"
                        : "current"
                    : "pending";
              return (
                <li key={step.key} className={`step-item ${state}`}>
                  <span className="step-dot" aria-hidden="true">
                    {state === "done" ? <CheckIcon size={10} /> : null}
                  </span>
                  <span className="step-label">{step.label}</span>
                </li>
              );
            })}
          </ol>
        </details>
      )}

      {current.error_message && (
        <div className="job-error-box" role="alert">
          <AlertIcon size={15} />
          <span>{current.error_message}</span>
        </div>
      )}

      <div className="job-card-footer">
        <div className="job-socket-state">
          {active ? (
            <>
              <span
                className={
                  socketState === "live"
                    ? "status-dot online"
                    : socketState === "offline"
                      ? "status-dot offline"
                      : "status-dot warn"
                }
              />
              <span>
                {socketState === "live"
                  ? "Live updates"
                  : socketState === "offline"
                    ? "Updates paused"
                    : "Connecting…"}
              </span>
              {socketState === "offline" && (
                <button type="button" className="inline-link" onClick={onRefresh}>
                  Refresh
                </button>
              )}
            </>
          ) : (
            <span className="muted-meta">
              {current.status === "completed" ? "Finished" : "Stopped"}
            </span>
          )}
        </div>

        <div className="job-actions">
          {readyRecording && (
            <button
              type="button"
              className="btn btn-primary btn-xs"
              onClick={() => onOpenStudio(readyRecording)}
            >
              <PlayIcon size={12} />
              <span>Play in Studio</span>
            </button>
          )}
          {active && (
            <button
              type="button"
              className="btn btn-ghost btn-xs"
              onClick={() => onCancel(current.id)}
            >
              Cancel
            </button>
          )}
          {(current.status === "failed" || current.status === "cancelled") && (
            <button
              type="button"
              className="btn btn-secondary btn-xs"
              onClick={() => onRetry(current.id)}
            >
              <RefreshIcon size={12} />
              <span>Retry</span>
            </button>
          )}
        </div>
      </div>
    </article>
  );
}

function Elapsed({ start, stop }: { start: string; stop?: string }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (stop) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [stop]);
  const utc = (stamp: string) => Date.parse(/[Z+-]\d\d:\d\d$|Z$/.test(stamp) ? stamp : stamp + "Z");
  return <span>Elapsed {formatDuration(((stop ? utc(stop) : now) - utc(start)) / 1000)}</span>;
}

function Resources() {
  const [stats, setStats] = useState<{
    cpu: number;
    ram: number;
    free_gib: number;
    gpu?: string[][];
  }>();
  useEffect(() => {
    let live = true;
    async function refresh() {
      try {
        const data = await requestJson<NonNullable<typeof stats>>("/api/settings/resources");
        if (live) setStats(data);
      } catch {
        if (live) setStats(undefined);
      }
    }
    void refresh();
    const id = setInterval(refresh, 4000);
    return () => {
      live = false;
      clearInterval(id);
    };
  }, []);
  return stats ? (
    <div className="metrics mono">
      <span>CPU {stats.cpu}%</span>
      <span>RAM {stats.ram}%</span>
      <span>{stats.free_gib} GiB free</span>
      {stats.gpu?.map(([name, load, used, total], i) => (
        <span key={i}>
          {name} · {load}% · {used}/{total} MiB
        </span>
      ))}
    </div>
  ) : null;
}
