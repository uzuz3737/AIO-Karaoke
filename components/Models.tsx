import { useEffect, useState } from "react";
import { requestJson } from "../lib/api";
type Catalog = { managed: boolean; models: { id: string; name: string; state: string }[] };
export default function Models({
  choose,
  active,
}: {
  choose: (name: string) => void;
  active: string;
}) {
  const [data, setData] = useState<Catalog | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  useEffect(() => {
    requestJson<Catalog>("/api/settings/models")
      .then(setData)
      .catch(() => setError("Could not verify installed models."));
  }, []);
  async function install(key: string) {
    setBusy(key);
    setError("");
    try {
      setData(await requestJson<Catalog>("/api/settings/models/" + key, { method: "POST" }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Installation failed.");
    } finally {
      setBusy("");
    }
  }
  return (
    <section className="panel">
      <h2>UVR 6 models</h2>
      <p className="panel-subtitle">
        Install weights in the project folder. Choose a verified model, then save your separation
        settings.
      </p>
      {!data && !error && <p role="status">Checking model files…</p>}
      {data && !data.managed && (
        <p>
          Model installation requires the project-managed UVR 6 environment. Run karaoke.py install
          or manage external models separately.
        </p>
      )}
      {data?.models.map((m) => (
        <div className="model" key={m.id}>
          <div>
            <strong>{m.name}</strong>
            <small>
              MDX · {m.state}
              {data.managed && active === m.name ? " · Selected" : ""}
            </small>
          </div>
          {data.managed &&
            (m.state === "verified" ? (
              <button className="btn btn-secondary" onClick={() => choose(m.name)}>
                Choose model
              </button>
            ) : m.state === "missing" ? (
              <button
                className="btn btn-primary"
                disabled={!!busy}
                onClick={() => void install(m.id)}
              >
                {busy === m.id ? "Installing…" : "Install"}
              </button>
            ) : (
              <span>Move the damaged file aside before reinstalling.</span>
            ))}
        </div>
      ))}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
