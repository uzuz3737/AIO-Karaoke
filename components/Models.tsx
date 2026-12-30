import { useEffect, useState } from "react";
import { requestJson } from "../lib/api";
import { formatDuration } from "../lib/format";

type UvrMethod = "mdx" | "vr" | "demucs";

type Model = {
  id: string;
  name: string;
  state: string;
  architecture: string;
  purpose: string;
  filename: string;
  method: UvrMethod | null;
  network?: string;
  publisher?: string | null;
  download_size?: number | null;
  model_name: string | null;
  alias?: string | null;
};

type Catalog = { managed: boolean; full_catalog: boolean; models: Model[] };
type Transfer = {
  id: string; elapsed: number; phase?: string; asset?: string; downloaded?: number;
  total?: number; speed?: number; eta?: number; file_number?: number; file_count?: number;
};
const installedStates = new Set(["verified", "installed", "installed for UVR"]);
const mib = (bytes: number) => (bytes / 1024 ** 2).toFixed(1);

const labels: Record<string, string> = {
  verified: "Verified",
  installed: "Installed",
  missing: "Available",
  manual: "Publisher download required",
  "installed for UVR": "Installed for UVR desktop",
  "needs setup": "Needs UVR setup",
  "checksum mismatch": "Checksum mismatch",
};

export default function Models({
  choose,
  active,
  method,
}: {
  choose: (name: string, method: UvrMethod) => Promise<void>;
  active: string;
  method: string;
}) {
  const [data, setData] = useState<Catalog | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [query, setQuery] = useState("");
  const [architecture, setArchitecture] = useState("");
  const [compatible, setCompatible] = useState(false);
  const [availability, setAvailability] = useState("");
  const [transfer, setTransfer] = useState<Transfer | null>(null);
  const [loading, setLoading] = useState(true);

  async function load() {
    setLoading(true);
    setError("");
    try {
      setData(
        await requestJson<Catalog>("/api/settings/models", {}, "Could not load the model catalog."),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load the model catalog.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
    let live = true;
    let previous = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const status = await requestJson<Transfer | null>("/api/settings/models/progress");
        if (!live) return;
        setTransfer(status);
        if (previous && !status) void load();
        previous = !!status;
      } catch {
        // Retry after a transient connection error.
      } finally {
        if (live) timer = setTimeout(poll, previous ? 700 : 1400);
      }
    }
    void poll();
    return () => { live = false; clearTimeout(timer); };
  }, []);

  async function change(model: Model) {
    setBusy(model.id);
    setError("");
    try {
      if (model.model_name && model.method) {
        await choose(model.model_name, model.method);
      } else {
        setData(await requestJson<Catalog>("/api/settings/models/" + model.id, { method: "POST" }));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update the model.");
    } finally {
      setBusy("");
    }
  }

  const models = data?.models ?? [];
  const architectures = [...new Set(models.map((model) => model.architecture))].sort();
  const filtered = models.filter(
    (model) =>
      (!architecture || architecture === model.architecture) &&
      (!availability || installedStates.has(model.state) === (availability === "installed")) &&
      (!compatible || (model.method && model.state !== "manual")) &&
      [model.name, model.filename, model.architecture, model.network, model.purpose]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );

  return (
    <section className="panel" aria-label="UVR 6 model catalog">
      <div className="panel-header">
        <div>
          <h2>UVR 6 model catalog</h2>
          <p className="panel-subtitle">
            Install public UVR models here. Models with a Select button can be used for the next
            karaoke separation. Use specialty models in UVR desktop.
          </p>
        </div>
        <button
          className="btn btn-secondary btn-sm"
          disabled={loading || !!busy}
          onClick={() => void load()}
        >
          Refresh
        </button>
      </div>
      {loading && <p role="status">Reading UVR’s catalog and checking local files…</p>}
      {data && !data.full_catalog && (
        <p role="status">
          {data.managed
            ? "The bundled catalog could not be loaded."
            : "Install UVR 6 under Settings → Components to browse the catalog."}
        </p>
      )}
      {error && (
        <p role="alert" className="notice notice-error">
          {error}
        </p>
      )}
      {transfer && (
        <div className="notice notice-info component-progress">
          <div role="status">
            <strong>{transfer.phase === "finalize" ? "Finishing installation" : "Downloading model"}</strong>
            {transfer.asset && <span className="component-progress-asset">{transfer.asset}</span>}
          </div>
          <progress aria-label="Model download progress" max={transfer.total || 1}
            value={transfer.phase === "download" && transfer.total ? transfer.downloaded : undefined} />
          <div className="component-progress-metrics">
            {transfer.downloaded != null && <span>{mib(transfer.downloaded)}{transfer.total ? ` / ${mib(transfer.total)}` : ""} MiB</span>}
            {!!transfer.speed && <span>{mib(transfer.speed)} MiB/s</span>}
            {transfer.eta != null && <span>Est. {formatDuration(transfer.eta)} left</span>}
            {transfer.file_count && transfer.file_count > 1 && <span>File {transfer.file_number} of {transfer.file_count}</span>}
            <span>Elapsed {formatDuration(transfer.elapsed)}</span>
          </div>
        </div>
      )}
      {data && (
        <>
          <div className="row-tools library-tools">
            <input
              className="text-input"
              type="search"
              aria-label="Search models"
              placeholder="Search models"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
            <label>
              Download status{" "}
              <select value={availability} onChange={(event) => setAvailability(event.target.value)}>
                <option value="">All</option>
                <option value="installed">Downloaded</option>
                <option value="other">Not downloaded</option>
              </select>
            </label>
            <label>
              Architecture{" "}
              <select
                value={architecture}
                onChange={(event) => setArchitecture(event.target.value)}
              >
                <option value="">All</option>
                {architectures.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </label>
            <label>
              <input
                type="checkbox"
                checked={compatible}
                onChange={(event) => setCompatible(event.target.checked)}
              />{" "}
              Karaoke compatible
            </label>
          </div>
          <p className="panel-subtitle" role="status">
            {filtered.length} of {models.length} models
          </p>
          {filtered.map((model) => {
            const selected =
              method === model.method && (active === model.model_name || active === model.alias);
            const canSelect = !!model.model_name;
            const canInstall = model.state === "missing";
            return (
              <div className="model" key={model.id}>
                <div>
                  <strong>{model.name}</strong>
                  <small>
                    {[
                      model.network && model.network !== model.architecture
                        ? model.network
                        : model.architecture,
                      model.purpose,
                      labels[model.state],
                      canInstall && model.download_size
                        ? Math.round(model.download_size / 1024 ** 2) + " MiB"
                        : "",
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </small>
                </div>
                {model.state === "manual" && model.publisher ? (
                  <a
                    className="btn btn-secondary"
                    href={model.publisher}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    Open publisher
                  </a>
                ) : selected ? (
                  <span className="pill pill-lime">Selected</span>
                ) : (
                  data.managed &&
                  (canSelect || canInstall) && (
                    <button
                      className={canSelect ? "btn btn-secondary" : "btn btn-primary"}
                      aria-label={(canSelect ? "Select " : "Install ") + model.name}
                      disabled={!!busy || !!transfer || loading}
                      onClick={() => void change(model)}
                    >
                      {busy === model.id
                        ? canSelect
                          ? "Selecting…"
                          : "Installing…"
                        : canSelect
                          ? "Select"
                          : "Install"}
                    </button>
                  )
                )}
              </div>
            );
          })}
        </>
      )}
    </section>
  );
}
