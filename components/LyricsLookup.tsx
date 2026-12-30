import { useState, type FormEvent } from "react";
import { ChevronDown, Search } from "lucide-react";
import { requestJson } from "../lib/api";
import { formatDuration } from "../lib/format";

type Reference = {
  id?: number;
  title: string;
  artist: string;
  album?: string | null;
  duration?: number | null;
  text: string;
  attribution: string | null;
};

export default function LyricsLookup({
  lyricsUrl,
  title,
  artist,
  musixmatch,
  hasDraft,
  disabled,
  onUse,
}: {
  lyricsUrl: string;
  title: string;
  artist: string;
  musixmatch: boolean;
  hasDraft: boolean;
  disabled: boolean;
  onUse: (text: string, attribution: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [queryTitle, setQueryTitle] = useState(title);
  const [queryArtist, setQueryArtist] = useState(artist);
  const [source, setSource] = useState<"lrclib" | "musixmatch">("lrclib");
  const [matches, setMatches] = useState<Reference[] | null>(null);
  const [selected, setSelected] = useState(0);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState("");
  const preview = matches?.[selected];
  const busy = disabled || searching;
  const canSearch = !busy && queryTitle.trim() && (source === "lrclib" || queryArtist.trim());

  async function search(event: FormEvent) {
    event.preventDefault();
    if (!canSearch) return;
    setSearching(true);
    setMatches(null);
    setSelected(0);
    setError("");
    const params = new URLSearchParams({ title: queryTitle.trim(), artist: queryArtist.trim() });
    try {
      const found =
        source === "musixmatch"
          ? [
              await requestJson<Reference>(
                lyricsUrl + "/licensed?" + params,
                {},
                "Could not fetch lyrics.",
              ),
            ]
          : await requestJson<Reference[]>(
              lyricsUrl + "/reference?" + params,
              {},
              "Could not fetch lyrics.",
            );
      setMatches(found);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not fetch lyrics.");
    } finally {
      setSearching(false);
    }
  }

  return (
    <details
      className="lyrics-lookup"
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>
        <Search size={17} aria-hidden="true" />
        <strong>Fetch lyrics</strong>
        <span>{musixmatch ? "LRCLIB or Musixmatch" : "LRCLIB"}</span>
        <ChevronDown size={16} aria-hidden="true" className="lyrics-chevron" />
      </summary>
      <div className="lyrics-lookup-body">
        <form className="lyrics-search-form" onSubmit={search}>
          <label className="field-group">
            Song title
            <input
              className="text-input"
              value={queryTitle}
              maxLength={250}
              disabled={busy}
              onChange={(event) => setQueryTitle(event.target.value)}
            />
          </label>
          <label className="field-group">
            Artist
            <input
              className="text-input"
              value={queryArtist}
              maxLength={250}
              disabled={busy}
              onChange={(event) => setQueryArtist(event.target.value)}
            />
          </label>
          {musixmatch && (
            <label className="field-group">
              Lyrics source
              <select
                className="text-input"
                value={source}
                disabled={busy}
                onChange={(event) => {
                  setSource(event.target.value as typeof source);
                  setMatches(null);
                  setError("");
                }}
              >
                <option value="lrclib">LRCLIB</option>
                <option value="musixmatch">Musixmatch</option>
              </select>
            </label>
          )}
          <button className="btn btn-secondary btn-sm" disabled={!canSearch}>
            <Search size={15} aria-hidden="true" />
            {searching ? "Searching…" : "Search lyrics"}
          </button>
        </form>
        {error && (
          <p className="lyrics-feedback lyrics-error" role="alert">
            {error}
          </p>
        )}
        {matches?.length === 0 && (
          <p role="status">No matching lyrics. Try another title or artist.</p>
        )}
        {preview && (
          <div className="lyrics-match-review">
            <label className="field-group">
              Recording match
              <select
                className="text-input"
                value={selected}
                onChange={(event) => setSelected(Number(event.target.value))}
              >
                {matches?.map((match, index) => (
                  <option key={match.id ?? index} value={index}>
                    {[
                      match.title,
                      match.artist,
                      match.album,
                      match.duration ? formatDuration(match.duration) : null,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </option>
                ))}
              </select>
            </label>
            <pre className="lyrics-preview" aria-label="Lyrics match preview" tabIndex={0}>
              {preview.text}
            </pre>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={busy}
              onClick={() => {
                setOpen(false);
                onUse(
                  preview.text,
                  preview.attribution ?? (source === "lrclib" ? "LRCLIB" : "Musixmatch"),
                );
              }}
            >
              {hasDraft ? "Replace draft lyrics" : "Use these lyrics"}
            </button>
          </div>
        )}
      </div>
    </details>
  );
}
