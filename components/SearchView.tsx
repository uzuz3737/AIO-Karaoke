import { Search, Music2 } from "lucide-react";
import { formatDuration } from "../lib/format";
import type { Recording, SearchResult } from "../types";
import { SongRows, type Collection } from "./LibraryView";
import YouTubePreview from "./YouTubePreview";

export default function SearchView({
  collection,
  local,
  results,
  recordings,
  select,
  selecting,
  searching,
  submitted,
  query,
  submit,
}: {
  collection: Collection;
  local: Recording[];
  recordings: Recording[];
  results: SearchResult[];
  select: (r: SearchResult) => void;
  selecting: string | null;
  searching: boolean;
  submitted: string;
  query: string;
  submit: () => void;
}) {
  const showResults = submitted && query.trim() === submitted;
  const saved = new Map(recordings.map((r) => [r.source_url, r]));
  const found = showResults ? results.flatMap((r) => saved.get(r.url) ?? []) : [];
  const matches = [...new Set([...found, ...local])];
  const videos = results.filter((r) => !saved.has(r.url));
  return (
    <div className="view-stack">
      {matches.length > 0 && (
        <section>
          <h2>In your library</h2>
          <SongRows songs={matches} collection={collection} />
        </section>
      )}
      {searching ? (
        <p role="status">
          <span className="spinner" /> Searching YouTube…
        </p>
      ) : showResults ? (
        <section>
          <h2>YouTube results</h2>
          {!videos.length ? (
            <p>
              {found.length
                ? "All results are already in your library."
                : "No matches. Try a different title or video link."}
            </p>
          ) : (
            <div className="tracks">
              {videos.map((r) => (
                <div className="track result" key={r.video_id}>
                  <div className="cover">
                    {r.thumbnail_url ? <img alt="" src={r.thumbnail_url} /> : <Music2 size={20} />}
                  </div>
                  <div className="song-copy">
                    <strong title={r.title}>{r.title}</strong>
                    <span>
                      {r.channel}
                      {r.duration ? " · " + formatDuration(r.duration) : ""}
                    </span>
                  </div>
                  <div className="row-tools">
                    <YouTubePreview
                      small
                      url={r.url}
                      title={r.title}
                      pause={collection.player.pause}
                    />
                    <button
                      className="btn btn-primary btn-sm"
                      disabled={!!selecting}
                      onClick={() => select(r)}
                    >
                      {selecting === r.video_id ? "Saving…" : "Prepare"}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      ) : (
        <div className="blank">
          <Search />
          <strong>{query.trim() ? "Look beyond your library" : "Find your next song"}</strong>
          <span>Search by song or artist, or paste a YouTube link above.</span>
          {query.trim() && (
            <button className="btn btn-primary" onClick={submit}>
              Search YouTube
            </button>
          )}
        </div>
      )}
    </div>
  );
}
