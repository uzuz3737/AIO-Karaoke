"use client";

import { useMemo, useState } from "react";
import { useJobProgress } from "../hooks/useJobProgress";
import {
  JOB_STATUS_LABELS,
  PIPELINE_STEPS,
  formatRelativeTime,
  formatStageLabel,
  getPipelineStepIndex,
  isJobActive,
  isJobFinished,
  isRecordingReady,
} from "../lib/format";
import type { ProcessingJob, QueueFilter, Recording } from "../types";
import ConfirmButton from "./ConfirmButton";
import {
  AlertIcon,
  CheckIcon,
  PlayIcon,
  QueueIcon,
  RefreshIcon,
} from "./Icons";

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
            Real-time progress updates via WebSocket for active jobs.
          </p>
        </div>

        <div className="panel-actions">
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onRefresh}
          >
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
  const readyRecording =
    current.status === "completed" && recording && isRecordingReady(recording)
      ? recording
      : null;

  return (
    <article className={`job-card status-${current.status}`}>
      <div className="job-card-top">
        <div className="job-card-heading">
          <div className="job-title-row">
            <strong>{recording?.title ?? `Local job #${current.id}`}</strong>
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

        <span className="job-percent mono">{current.progress}%</span>
      </div>

      <div
        className="progress-track"
        role="progressbar"
        aria-label={`Job progress: ${current.progress}%`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={current.progress}
      >
        <div
          className={`progress-fill status-${current.status}`}
          style={{ width: `${current.progress}%` }}
        />
      </div>

      {current.recording_id !== null && (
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
                <button
                  type="button"
                  className="inline-link"
                  onClick={onRefresh}
                >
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
