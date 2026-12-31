"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Captions, Clapperboard, Cpu, AudioLines } from "lucide-react";
import { requestJson } from "../lib/api";
import { formatDuration } from "../lib/format";
import ConfirmButton from "./ConfirmButton";
import Modal from "./Modal";

type ComponentId = "media" | "uvr" | "uvr-cuda" | "asr" | "asr-cuda" | "qwen" | "mfa";
type Component = {
  id: ComponentId;
  installed: boolean;
  managed: boolean;
  supported: boolean;
  external: boolean;
  active: boolean;
};
type Operation = {
  action: "install" | "remove";
  selected: ComponentId[];
  current: ComponentId;
  completed: ComponentId[];
  state: "running" | "completed" | "failed";
  error: string | null;
  elapsed_seconds?: number;
  progress?: {
    phase: string;
    asset: string | null;
    downloaded: number | null;
    total: number | null;
    manager: "uv" | "pip" | null;
  };
};
export type SetupStatus = {
  initialized: boolean;
  components: Component[];
  operation: Operation | null;
};

const items = {
  media: { title: "FFmpeg", detail: "Prepare audio and play saved video.", icon: Clapperboard },
  uvr: {
    title: "UVR 6",
    detail: "Separate vocals and instrumental. Includes the HQ 5 model.",
    icon: AudioLines,
  },
  "uvr-cuda": {
    title: "UVR 6 for NVIDIA",
    detail: "CUDA acceleration for supported NVIDIA GPUs on Linux or Windows.",
    icon: Cpu,
  },
  asr: {
    title: "Lyric transcription",
    detail: "Generate timed subtitles locally with faster-whisper.",
    icon: Captions,
  },
  "asr-cuda": {
    title: "Whisper for NVIDIA",
    detail: "CUDA libraries for Whisper on x64 Linux and Windows. Includes Lyric transcription.",
    icon: Cpu,
  },
  qwen: { title: "Qwen3 singing transcription", detail: "Local 1.7B model. Downloads weights on first use.", icon: Captions },
  mfa: { title: "Local lyric alignment", detail: "Time lyrics with a language model you choose.", icon: Captions },
};

const steps: Record<string, string> = {
  bootstrap: "Setting up uv",
  download: "Downloading",
  verify: "Verifying checksum",
  extract: "Extracting",
  torch: "Installing PyTorch",
  uvr_runtime: "Installing UVR 6 dependencies",
  asr: "Installing transcription dependencies",
  asr_cuda: "Installing Whisper CUDA libraries",
  qwen: "Installing Qwen transcription dependencies",
  aligner: "Installing Montreal Forced Aligner",
  python_packages: "Installing Python packages",
  check: "Checking installation",
  finalize: "Finishing installation",
  remove: "Removing local files",
};

function InstallProgress({ operation }: { operation: Operation }) {
  const { progress, elapsed_seconds, action } = operation;
  const phase = progress?.phase ?? "";
  const step = steps[phase] ?? "Preparing…";
  const downloaded = phase === "download" ? progress?.downloaded : null;
  const total = progress?.total;
  const knownSize = downloaded != null && total != null && total > 0;

  return (
    <div className="notice notice-info component-progress">
      <div className="component-progress-heading" role="status">
        <strong>
          {action === "install" ? "Installing " : "Removing "}
          {items[operation.current].title}
        </strong>
        <span>
          {operation.completed.length} of {operation.selected.length} done
        </span>
        <span className="component-progress-step">
          {step}
          {progress?.manager ? ` with ${progress.manager}` : ""}
          {progress?.asset && <span className="component-progress-asset">{progress.asset}</span>}
        </span>
      </div>
      <progress
        aria-label="Current component progress"
        max={knownSize ? total : 1}
        value={knownSize ? Math.min(downloaded, total) : undefined}
      />
      <div className="component-progress-metrics">
        {downloaded != null && (
          <span>
            {(downloaded / 1024 ** 2).toFixed(1)}
            {knownSize ? ` / ${(total / 1024 ** 2).toFixed(1)}` : ""} MiB
          </span>
        )}
        <span>Elapsed {formatDuration(elapsed_seconds)}</span>
      </div>
    </div>
  );
}

export default function ComponentsSetup({
  firstRun = false,
  done,
  onChange,
}: {
  firstRun?: boolean;
  done?: () => void;
  onChange?: () => void;
}) {
  const [data, setData] = useState<SetupStatus | null>(null);
  const [selected, setSelected] = useState<ComponentId[]>([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const operation = data?.operation;
  const running = operation?.state === "running";
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;
  const wasRunning = useRef(false);
  const seeded = useRef(false);

  const apply = useCallback(
    (status: SetupStatus) => {
      const active = status.operation?.state === "running";
      if (wasRunning.current && !active) onChangeRef.current?.();
      wasRunning.current = active;
      setData(status);
      if (firstRun && !seeded.current) {
        seeded.current = true;
        const missing = status.components.filter(
          (component) => !component.installed && !component.external && component.supported,
        );
        const hasUvr = status.components.some(
          (component) => component.id.startsWith("uvr") && component.installed,
        );
        setSelected(
          missing
            .filter(({ id }) => id === "media" || (id === "uvr" && !hasUvr))
            .map(({ id }) => id),
        );
      }
    },
    [firstRun],
  );

  const refresh = useCallback(async () => {
    try {
      apply(
        await requestJson<SetupStatus>("/api/components", {}, "Could not read component status."),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not read component status.");
    }
  }, [apply]);

  useEffect(() => {
    void refresh();
  }, [refresh]);
  useEffect(() => {
    // Poll while any browser has this view open so maintenance started in
    // another tab and completion after a reload are both visible.
    const timer = window.setInterval(() => void refresh(), running ? 1200 : 4000);
    return () => window.clearInterval(timer);
  }, [refresh, running]);

  async function change(action: "install" | "remove", components: ComponentId[]) {
    setSending(true);
    setError("");
    try {
      apply(
        await requestJson<SetupStatus>(
          "/api/components/operations",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action, components }),
          },
          "Could not start component maintenance.",
        ),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start component maintenance.");
    } finally {
      setSending(false);
    }
  }

  async function finish() {
    if (running || sending) return;
    setSending(true);
    setError("");
    try {
      await requestJson("/api/components/setup", { method: "PUT" }, "Could not finish setup.");
      done?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not finish setup.");
      setSending(false);
    }
  }

  const available =
    data?.components
      .filter(
        (component) =>
          selected.includes(component.id) &&
          component.supported &&
          !component.installed &&
          !component.external,
      )
      .map((component) => component.id) ?? [];

  const content = (
    <div className="component-content">
      <p>
        {firstRun
          ? "Choose what you want to install on the server. To play existing tracks, you can continue without adding anything."
          : "Add or remove project-managed tools. Songs, playlists and cached models are kept."}
      </p>
      {error && (
        <div className="notice notice-error" role="alert">
          {error}
        </div>
      )}
      {!data && !error && <p role="status">Checking this server…</p>}
      {operation && running && <InstallProgress operation={operation} />}
      {operation && !running && (
        <div
          className={operation.state === "failed" ? "notice notice-error" : "notice notice-info"}
          role={operation.state === "failed" ? "alert" : "status"}
        >
          {operation.error ??
            (operation.action === "install" ? "Installation complete." : "Removal complete.")}
        </div>
      )}
      <div className="component-list">
        {data?.components.map((component) => {
          const { id, supported, managed, installed, external, active } = component;
          const { title, detail, icon: Icon } = items[id];
          const label = external
            ? "Provided by this server"
            : installed
              ? active
                ? "Ready"
                : "Installed"
              : !supported
                ? "Unavailable on this host"
                : managed
                  ? "Incomplete"
                  : "Optional";
          const changing = running && operation.current === id;
          return (
            <div className="component-card" key={id}>
              <span className="component-icon">
                <Icon size={19} aria-hidden="true" />
              </span>
              <div>
                <strong>{title}</strong>
                <p>{detail}</p>
                <small>
                  {changing
                    ? operation.action === "install"
                      ? "Installing…"
                      : "Removing…"
                    : label}
                </small>
              </div>
              {firstRun ? (
                !installed &&
                supported &&
                !external && (
                  <input
                    type="checkbox"
                    aria-label={"Install " + title}
                    checked={selected.includes(id)}
                    disabled={running || sending}
                    onChange={(event) => {
                      const checked = event.target.checked;
                      setSelected((current) =>
                        checked
                          ? [
                              ...current.filter(
                                (key) => !(id.startsWith("uvr") && key.startsWith("uvr")),
                              ),
                              id,
                            ]
                          : current.filter((key) => key !== id),
                      );
                    }}
                  />
                )
              ) : (
                <div className="component-actions">
                  {!installed && supported && !external && (
                    <button
                      className="btn btn-secondary btn-sm"
                      aria-label={"Install " + title}
                      disabled={running || sending}
                      onClick={() => void change("install", [id])}
                    >
                      Install
                    </button>
                  )}
                  {managed && (
                    <ConfirmButton
                      label={"Remove " + title}
                      confirmLabel="Remove component?"
                      variant="danger"
                      disabled={running || sending}
                      onConfirm={() => change("remove", [id])}
                    />
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
      {firstRun && (
        <div className="component-footer">
          <button
            className="btn btn-secondary"
            disabled={running || sending}
            onClick={() => void finish()}
          >
            {operation?.state === "completed" || !available.length
              ? "Continue to studio"
              : "Skip for now"}
          </button>
          {available.length > 0 && (
            <button
              className="btn btn-primary"
              disabled={running || sending}
              onClick={() => void change("install", available)}
            >
              Install selected
            </button>
          )}
        </div>
      )}
    </div>
  );

  if (firstRun)
    return (
      <Modal title="Set up Karaoke" close={() => void finish()}>
        {content}
      </Modal>
    );
  return (
    <section className="panel" aria-label="Optional components">
      <h2>Components</h2>
      {content}
    </section>
  );
}
