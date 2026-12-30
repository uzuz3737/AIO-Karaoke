import { useState } from "react";
import type { Playback } from "../hooks/usePlayback";
import { formatDuration } from "../lib/format";
import ConfirmButton from "./ConfirmButton";
import { PlayIcon, XIcon } from "./Icons";

export default function Setlist({
  player: p,
  library,
  lists = false,
}: {
  lists?: boolean;
  player: Playback;
  library: () => void;
}) {
  const [name, setName] = useState("");
  const { queue, playlists, current, repeat, countdown } = p.session;
  const songs = current && p.recording ? [current, ...queue] : queue;
  function move(from: number, to: number) {
    if (from < 0 || from >= queue.length || to < 0 || to >= queue.length) return;
    const copy = queue.slice();
    copy.splice(to, 0, ...copy.splice(from, 1));
    p.update({ queue: copy });
  }
  function shuffle() {
    const copy = queue.slice();
    for (let i = copy.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [copy[i], copy[j]] = [copy[j], copy[i]];
    }
    p.update({ queue: copy });
  }
  if (!p.ready) return <p>Loading playback…</p>;
  return (
    <div className="view-stack setlist">
      {!lists ? (
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2>Up next</h2>
              <p className="panel-subtitle">
                {queue.length} queued ·{" "}
                {formatDuration(queue.reduce((a, e) => a + (p.find(e)?.duration ?? 0), 0))}{" "}
                remaining in queue
              </p>
            </div>
            <button className="btn btn-primary" onClick={library}>
              Add songs
            </button>
          </div>
          {p.recording && (
            <div className="now">
              <small>
                {[p.playing ? "Playing" : "Selected", current?.singer].filter(Boolean).join(" · ")}
              </small>
              <strong>{p.recording.title}</strong>
            </div>
          )}
          <div className="row-tools">
            <button
              className="btn btn-secondary btn-sm"
              disabled={!p.next}
              onClick={() => p.advance()}
            >
              {p.recording ? "Skip to next" : "Start queue"}
            </button>
            <button
              className="btn btn-secondary btn-sm"
              disabled={queue.length < 2}
              onClick={shuffle}
            >
              Shuffle
            </button>
            <label>
              Repeat{" "}
              <select
                value={repeat}
                onChange={(e) => p.update({ repeat: e.target.value as typeof repeat })}
              >
                <option value="off">Off</option>
                <option value="one">Song</option>
                <option value="all">Queue</option>
              </select>
            </label>
            <label>
              Countdown{" "}
              <select
                value={countdown}
                onChange={(e) => p.update({ countdown: Number(e.target.value) })}
              >
                {[0, 3, 5, 10].map((n) => (
                  <option key={n} value={n}>
                    {n ? n + "s" : "Off"}
                  </option>
                ))}
              </select>
            </label>
            {!!queue.length && (
              <ConfirmButton
                label="Clear queue"
                confirmLabel="Clear upcoming songs?"
                busyLabel="Clearing"
                onConfirm={() => p.update({ queue: [] })}
              />
            )}
          </div>
          {!queue.length && (
            <p className="panel-subtitle">
              Choose Add to queue in the Library to line up your next song.
            </p>
          )}
          {queue.map((item, i) => {
            const rec = p.find(item);
            return (
              <div
                className="set-row"
                key={i}
                draggable
                onDragStart={(e) => e.dataTransfer.setData("application/x-karaoke", String(i))}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  const index = parseInt(e.dataTransfer.getData("application/x-karaoke"));
                  if (Number.isInteger(index)) move(index, i);
                }}
              >
                <span className="mono">{i + 1}</span>
                <button
                  className="icon-btn"
                  aria-label={"Play " + rec?.title}
                  disabled={!rec}
                  onClick={() =>
                    p.now(
                      item,
                      queue.filter((_, j) => i !== j),
                    )
                  }
                >
                  <PlayIcon size={16} />
                </button>
                <div className="recording-row-copy">
                  <strong>{rec?.title ?? "Unavailable"}</strong>
                  <span>
                    {rec?.artist} · {formatDuration(rec?.duration)}
                  </span>
                </div>
                <input
                  className="text-input"
                  placeholder="Singer"
                  aria-label={"Singer " + (i + 1)}
                  maxLength={80}
                  value={item.singer}
                  onChange={(e) =>
                    p.update({
                      queue: queue.map((s, j) => (i === j ? { ...s, singer: e.target.value } : s)),
                    })
                  }
                />
                <div className="row-tools">
                  <button
                    className="icon-btn"
                    aria-label="Move up"
                    disabled={!i}
                    onClick={() => move(i, i - 1)}
                  >
                    ↑
                  </button>
                  <button
                    className="icon-btn"
                    aria-label="Move down"
                    disabled={i === queue.length - 1}
                    onClick={() => move(i, i + 1)}
                  >
                    ↓
                  </button>
                  <button
                    className="icon-btn"
                    aria-label="Remove from queue"
                    onClick={() => p.update({ queue: queue.filter((_, j) => i !== j) })}
                  >
                    <XIcon size={15} />
                  </button>
                </div>
              </div>
            );
          })}
        </section>
      ) : (
        <section className="panel">
          <h2>Save a playlist</h2>
          <p className="panel-subtitle">
            {songs.length
              ? "Save the current song and queue together. Playing a playlist replaces your queue."
              : "Add songs to Up next to create your first playlist."}
          </p>
          <form
            className="row-tools"
            onSubmit={(e) => {
              e.preventDefault();
              p.update({ playlists: [...playlists, { name: name.trim(), songs }] });
              setName("");
            }}
          >
            <input
              className="text-input"
              aria-label="Playlist name"
              value={name}
              maxLength={80}
              placeholder="Playlist name"
              onChange={(e) => setName(e.target.value)}
            />
            <button
              className="btn btn-secondary"
              disabled={
                !name.trim() || !songs.length || songs.length > 2000 || playlists.length >= 200
              }
            >
              Save current song &amp; queue
            </button>
          </form>
          {playlists.map((list, i) => (
            <div className="set-row" key={i}>
              <strong>
                {list.name} · {list.songs.length}
              </strong>
              <button
                className="btn btn-primary btn-sm"
                disabled={!list.songs.some((e) => p.find(e))}
                onClick={() => {
                  const [head, ...rest] = list.songs.filter((e) => p.find(e));
                  if (head) p.now(head, rest);
                }}
              >
                Play playlist
              </button>
              <button className="btn btn-secondary btn-sm" onClick={() => p.append(list.songs)}>
                Append
              </button>
              <button
                className="btn btn-ghost btn-sm"
                onClick={() => {
                  const value = window.prompt("Playlist name", list.name)?.trim();
                  if (value)
                    p.update({
                      playlists: playlists.map((s, j) =>
                        i === j ? { ...s, name: value.slice(0, 80) } : s,
                      ),
                    });
                }}
              >
                Rename
              </button>
              <ConfirmButton
                label="Delete"
                confirmLabel="Delete playlist?"
                busyLabel="Deleting"
                onConfirm={() => p.update({ playlists: playlists.filter((_, j) => i !== j) })}
              />
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
