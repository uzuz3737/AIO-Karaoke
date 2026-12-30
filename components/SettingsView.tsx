"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { api } from "../lib/api";
import { formatCompactVersion } from "../lib/format";
import type { SettingsData } from "../types";
import Models from "./Models";
import ComponentsSetup from "./ComponentsSetup";
import type { Playback } from "../hooks/usePlayback";
import ConfirmButton from "./ConfirmButton";
import { AlertIcon, CheckIcon, CpuIcon, RefreshIcon } from "./Icons";

const DEVICE_PRESETS = [
  { id: "auto", label: "Auto", hint: "GPU when available" },
  { id: "cpu", label: "CPU", hint: "Compatible everywhere" },
  { id: "cuda:0", label: "CUDA 0", hint: "Primary GPU" },
] as const;

const CORE_INFO: Array<[string, string]> = [
  ["python", "Python"],
  ["ffmpeg", "FFmpeg"],
  ["ffprobe", "FFprobe"],
  ["nextjs", "Next.js"],
  ["react", "React"],
  ["typescript", "TypeScript"],
];

const STACK_INFO: Array<[string, string]> = [
  ["uvr6", "UVR 6 CLI"],
  ["uvr_device", "UVR compute detection"],
  ["pytorch", "MelBand PyTorch"],
  ["melband_roformer", "MelBand RoFormer"],
  ["yt_dlp", "yt-dlp"],
  ["fastapi", "FastAPI"],
  ["sqlalchemy", "SQLAlchemy"],
  ["pydantic", "Pydantic"],
  ["uvicorn", "Uvicorn"],
];

interface SettingsViewProps {
  player: Playback;
  finishedJobCount: number;
  recordingCount: number;
  activeJobCount: number;
  onRefreshDashboard: () => Promise<void>;
  onAllRecordingsCleared: () => void;
}

export default function SettingsView({
  player,
  finishedJobCount,
  recordingCount,
  activeJobCount,
  onRefreshDashboard,
  onAllRecordingsCleared,
}: SettingsViewProps) {
  const [tab, setTab] = useState("Separation");
  const [data, setData] = useState<SettingsData | null>(null);
  const [engine, setEngine] = useState("uvr6");
  const [method, setMethod] = useState("mdx");
  const [modelName, setModelName] = useState("");
  const [device, setDevice] = useState("auto");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [clearingRecordings, setClearingRecordings] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const settings = await api.getSettings();
      setData(settings);
      setEngine(settings.engine);
      setMethod(settings.method);
      setModelName(settings.model_name);
      setDevice(settings.device);
      setError("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load settings");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const isDirty = Boolean(
    data &&
    (engine !== data.engine ||
      method !== data.method ||
      modelName !== data.model_name ||
      device !== data.device),
  );

  async function handleSave(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError("");
    setMessage("");
    try {
      await api.updateSettings(modelName.trim(), device.trim(), engine, method);
      setMessage("Settings saved. New separations will use these preferences.");
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not save settings");
    } finally {
      setSaving(false);
    }
  }

  async function handleClearFinished() {
    setClearing(true);
    setError("");
    setMessage("");
    try {
      const result = await api.clearFinishedJobs();
      await onRefreshDashboard();
      setMessage(
        `Cleared ${result.cleared} finished ${result.cleared === 1 ? "job" : "jobs"}. Recordings and model weights were kept.`,
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not clear finished jobs");
    } finally {
      setClearing(false);
    }
  }

  async function handleClearAllRecordings() {
    setClearingRecordings(true);
    setError("");
    setMessage("");
    try {
      const result = await api.clearAllRecordings();
      onAllRecordingsCleared();
      await onRefreshDashboard();
      setMessage(
        `Deleted ${result.cleared} ${result.cleared === 1 ? "recording" : "recordings"} and their stored audio stems. Model weights were kept.`,
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not delete recordings");
    } finally {
      setClearingRecordings(false);
    }
  }

  if (loading && !data) {
    return (
      <section className="panel">
        <div className="empty-state" role="status">
          <span className="spinner spinner-lg" aria-hidden="true" />
          <h3>Loading settings…</h3>
        </div>
      </section>
    );
  }

  if (!data) {
    return (
      <section className="panel">
        <div className="empty-state" role="alert">
          <div className="empty-icon empty-icon-error">
            <AlertIcon size={22} />
          </div>
          <h3>Settings unavailable</h3>
          <p>{error || "Could not connect to the backend settings endpoint."}</p>
          <button type="button" className="btn btn-secondary" onClick={() => void load()}>
            <RefreshIcon size={14} />
            <span>Retry</span>
          </button>
        </div>
      </section>
    );
  }

  return (
    <div className="view-stack">
      <div className="tabs">
        {["Separation", "Components", "Models", "Playback", "Storage", "System"].map((t) => (
          <button
            key={t}
            aria-pressed={tab === t}
            onClick={() => {
              setTab(t);
              setMessage("");
              setError("");
            }}
          >
            {t}
          </button>
        ))}
      </div>
      {tab === "Components" && (
        <ComponentsSetup
          onChange={() => {
            void load();
            void onRefreshDashboard();
          }}
        />
      )}
      {tab === "Playback" && (
        <section className="panel">
          <h2>Playback</h2>
          <p className="panel-subtitle">
            Queue changes are saved automatically. Use the mixer in the player to adjust stems and
            local video timing.
          </p>
          <div className="row-tools">
            <label>
              Countdown
              <select
                disabled={!player.ready}
                value={player.session.countdown}
                onChange={(e) => player.update({ countdown: +e.target.value })}
              >
                {[0, 3, 5, 10].map((n) => (
                  <option value={n} key={n}>
                    {n ? n + " seconds" : "Off"}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Repeat
              <select
                disabled={!player.ready}
                value={player.session.repeat}
                onChange={(e) => player.update({ repeat: e.target.value as "one" | "all" | "off" })}
              >
                <option value="off">Off</option>
                <option value="one">Song</option>
                <option value="all">Queue</option>
              </select>
            </label>
          </div>
        </section>
      )}
      {tab === "Models" && (
        <Models
          active={data.engine === "uvr6" ? data.model_name : ""}
          method={data.method}
          choose={async (name, modelMethod) => {
            const modelDevice = data.engine === "uvr6" ? data.device : "auto";
            await api.updateSettings(name, modelDevice, "uvr6", modelMethod);
            setData({
              ...data,
              engine: "uvr6",
              method: modelMethod,
              device: modelDevice,
              model_name: name,
            });
            setEngine("uvr6");
            setMethod(modelMethod);
            setModelName(name);
            setDevice(modelDevice);
          }}
        />
      )}

      {error && (
        <div className="notice notice-error" role="alert">
          <AlertIcon size={16} />
          <span>{error}</span>
        </div>
      )}
      {message && (
        <div className="notice notice-success" role="status">
          <CheckIcon size={16} />
          <span>{message}</span>
        </div>
      )}

      {tab === "Separation" && (
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2>Separation engine</h2>
              <p className="panel-subtitle">
                Applies to the next separation. Existing stems are reused.
              </p>
            </div>
            <CpuIcon size={20} className="muted-icon" />
          </div>

          <form className="settings-form" onSubmit={handleSave}>
            <div className="field-group">
              <label htmlFor="engine">Engine</label>
              <select
                className="text-input"
                id="engine"
                value={engine}
                onChange={(e) => {
                  setEngine(e.target.value);
                  setMethod(e.target.value === data.engine ? data.method : "mdx");
                  setDevice("auto");
                  setModelName(
                    e.target.value === data.engine
                      ? data.model_name
                      : e.target.value === "native"
                        ? "melband-roformer-kim-vocals"
                        : "UVR-MDX-NET Inst HQ 5",
                  );
                }}
              >
                <option value="uvr6">UVR 6 CLI (default)</option>
                <option value="native">MelBand RoFormer</option>
              </select>
              {engine === "uvr6" && (
                <>
                  <label htmlFor="method">Two-stem method</label>
                  <select
                    id="method"
                    className="text-input"
                    value={method}
                    onChange={(e) => setMethod(e.target.value)}
                  >
                    <option value="mdx">MDX</option>
                    <option value="vr">VR</option>
                    <option value="demucs">Demucs</option>
                  </select>
                  <p className="panel-subtitle">
                    {data.info.uvr6 === "not-installed"
                      ? "Open Components to install UVR 6."
                      : "Open Models to verify or install project-managed UVR weights."}
                  </p>
                </>
              )}
            </div>
            <div className="field-group">
              <label htmlFor="setting-model">Model name</label>
              <input
                id="setting-model"
                className="text-input mono"
                value={modelName}
                onChange={(event) => setModelName(event.target.value)}
                required
              />
            </div>

            <div className="field-group">
              <label htmlFor="setting-device">Compute device</label>
              {engine === "uvr6" && data.info.uvr_device && (
                <p className="panel-subtitle">
                  {data.info.uvr_device}
                  {data.info.uvr_device.includes("CPU only") &&
                    (data.info.uvr_device.includes("+cu128") ? (
                      <>
                        . CUDA is installed. Check that this server can see the NVIDIA GPU and its
                        driver.
                      </>
                    ) : (
                      <>. For NVIDIA CUDA, install UVR 6 for NVIDIA under Components.</>
                    ))}
                </p>
              )}
              <div className="device-presets" role="group" aria-label="Quick device presets">
                {DEVICE_PRESETS.filter((p) => engine === "native" || p.id !== "cuda:0").map(
                  (preset) => (
                    <button
                      key={preset.id}
                      type="button"
                      className={device === preset.id ? "device-preset active" : "device-preset"}
                      onClick={() => setDevice(preset.id)}
                    >
                      <strong>{preset.label}</strong>
                      <span>{preset.hint}</span>
                    </button>
                  ),
                )}
              </div>
              <input
                id="setting-device"
                className="text-input mono"
                value={device}
                onChange={(event) => setDevice(event.target.value)}
                placeholder={engine === "native" ? "auto, cpu, or cuda:0" : "auto or cpu"}
                required
              />
            </div>

            <div className="form-footer">
              <button type="submit" className="btn btn-primary" disabled={saving || !isDirty}>
                {saving ? "Saving…" : "Save preferences"}
              </button>
              {isDirty && (
                <button
                  type="button"
                  className="btn btn-text"
                  onClick={() => {
                    setEngine(data.engine);
                    setMethod(data.method);
                    setModelName(data.model_name);
                    setDevice(data.device);
                  }}
                >
                  Reset
                </button>
              )}
            </div>
          </form>
        </section>
      )}

      {tab === "Storage" && (
        <section className="panel settings-side-card">
          <div className="panel-header">
            <div>
              <h2>Queue &amp; storage</h2>
              <p className="panel-subtitle">
                Clean up finished queue items or remove saved recordings.
              </p>
            </div>
          </div>

          <div className="maintenance-stack">
            <div className="maintenance-box">
              <div>
                <strong>Clear finished jobs</strong>
                <p>
                  Removes completed, failed, and cancelled queue entries. All downloaded recordings,
                  stems, and model weights remain intact.
                </p>
              </div>
              <ConfirmButton
                label={
                  finishedJobCount > 0 ? `Clear ${finishedJobCount} finished` : "No finished jobs"
                }
                confirmLabel="Confirm clear?"
                busyLabel="Clearing…"
                busy={clearing}
                disabled={finishedJobCount === 0}
                variant="danger"
                onConfirm={handleClearFinished}
              />
            </div>

            <div className="maintenance-box maintenance-box-danger">
              <div>
                <strong>Delete all recordings</strong>
                <p>
                  Permanently removes all library recordings, downloaded sources, normalized audio,
                  and separated stems. Model weights are kept.
                  {activeJobCount > 0 ? " Wait for active processing jobs to finish first." : ""}
                </p>
              </div>
              <ConfirmButton
                label={recordingCount > 0 ? `Delete all (${recordingCount})` : "Library is empty"}
                confirmLabel="Delete everything?"
                busyLabel="Deleting…"
                busy={clearingRecordings}
                disabled={recordingCount === 0 || activeJobCount > 0}
                variant="danger"
                onConfirm={handleClearAllRecordings}
              />
            </div>
          </div>
        </section>
      )}

      {tab === "System" && (
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2>Environment diagnostics</h2>
              <p className="panel-subtitle">
                Installed runtimes and libraries detected on this machine.
              </p>
            </div>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => void load()}>
              <RefreshIcon size={14} />
              <span>Re-check</span>
            </button>
          </div>

          <div className="diagnostics-columns">
            <div>
              <h3 className="diagnostics-heading">Core tools &amp; frontend</h3>
              <dl className="diagnostics-list">
                {CORE_INFO.map(([key, label]) => {
                  const raw = data.info[key];
                  const missing = raw === "not-installed";
                  return (
                    <div key={key} className="diagnostics-row" title={raw}>
                      <dt>
                        <span className={missing ? "diag-dot missing" : "diag-dot ok"} />
                        <span>{label}</span>
                      </dt>
                      <dd className={missing ? "mono missing" : "mono"}>
                        {formatCompactVersion(raw)}
                      </dd>
                    </div>
                  );
                })}
              </dl>
            </div>

            <div>
              <h3 className="diagnostics-heading">Backend &amp; ML stack</h3>
              <dl className="diagnostics-list">
                {STACK_INFO.map(([key, label]) => {
                  const raw = data.info[key];
                  const missing = raw === "not-installed";
                  return (
                    <div key={key} className="diagnostics-row" title={raw}>
                      <dt>
                        <span className={missing ? "diag-dot missing" : "diag-dot ok"} />
                        <span>{label}</span>
                      </dt>
                      <dd className={missing ? "mono missing" : "mono"}>
                        {formatCompactVersion(raw)}
                      </dd>
                    </div>
                  );
                })}
              </dl>
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
