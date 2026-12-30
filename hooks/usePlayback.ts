"use client";

import { useMemo, useEffect, useRef, useState } from "react";
import { requestJson } from "../lib/api";
import { isRecordingReady } from "../lib/format";
import type { Recording } from "../types";

export type Entry = { id: number; created: string; singer: string };
type Session = {
  current: Entry | null;
  queue: Entry[];
  favorites: Entry[];
  history: Entry[];
  playlists: { name: string; songs: Entry[] }[];
  repeat: "off" | "one" | "all";
  countdown: number;
};
const empty: Session = {
  current: null,
  queue: [],
  favorites: [],
  history: [],
  playlists: [],
  repeat: "off",
  countdown: 0,
};
export const entry = (r: Recording, singer = ""): Entry => ({
  id: r.id,
  created: r.created_at,
  singer,
});

export function usePlayback(recordings: Recording[], report: (message: string) => void) {
  const [session, setSession] = useState<Session>(empty);
  const [ready, setReady] = useState(false);
  const [play, setPlay] = useState(false);
  const [turn, setTurn] = useState(0);
  const [delay, setDelay] = useState(0);
  const revision = useRef(0);
  const saved = useRef<Session>(empty);
  const saving = useRef(Promise.resolve());
  const [failure, setFailure] = useState("");
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let live = true;
    requestJson<Session & { revision: number }>("/api/playback")
      .then(({ revision: v, ...state }) => {
        if (!live) return;
        revision.current = v;
        saved.current = state;
        setSession(state);
        setReady(true);
      })
      .catch(() => {
        if (live) setFailure("Could not restore playback. Reload to retry.");
      });
    return () => {
      live = false;
    };
  }, []);
  useEffect(() => {
    if (!ready || saved.current === session) return;
    saving.current = saving.current.then(async () => {
      try {
        const result = await requestJson<{ revision: number }>(
          "/api/playback",
          {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ...session, revision: revision.current }),
          },
          "Playback was not saved.",
        );
        revision.current = result.revision;
        saved.current = session;
        setFailure("");
      } catch (error) {
        setFailure(error instanceof Error ? error.message : "Playback was not saved.");
      }
    });
  }, [session, ready, retry]);
  useEffect(() => {
    if (!delay) return;
    const id = setTimeout(() => setDelay((n) => Math.max(0, n - 1)), 1000);
    return () => clearTimeout(id);
  }, [delay]);
  const playable = useMemo(
    () => new Map(recordings.filter(isRecordingReady).map((r) => [r.id, r])),
    [recordings],
  );
  const find = (item: Entry | null) => {
    if (!item) return;
    const recording = playable.get(item.id);
    return recording?.created_at === item.created ? recording : undefined;
  };
  const valid = (e: Entry) => !!find(e);
  const { current, queue, history, repeat } = session;
  const recording = find(current);
  const next = find(queue.find(valid) ?? null);
  const update = (patch: Partial<Session>) => setSession((s) => ({ ...s, ...patch }));
  function select(item: Entry, rest = queue, wait = 0, previous = history) {
    if (!find(item)) return;
    update({ current: item, queue: rest, history: previous.slice(-100) });
    setPlay(true);
    setDelay(wait);
    setTurn((t) => t + 1);
  }
  function now(item: Entry, rest = queue) {
    select(item, rest, 0, current && recording ? [...history, current] : history);
  }
  function append(items: Entry[], first = false) {
    const songs = items.filter(valid);
    if (!songs.length) {
      report("No playable songs in this selection.");
      return;
    }
    if (songs.length + queue.length > 2000) {
      report("Queue limit is 2,000 songs.");
      return;
    }
    update({ queue: first ? [...songs, ...queue] : [...queue, ...songs] });
    report(first ? "Added to the front of Up next" : "Added to Up next");
  }
  function advance(reason: "ended" | "skip" | "error" = "skip") {
    const wait = reason === "ended" ? session.countdown : 0;
    if (reason === "ended" && repeat === "one" && current) {
      select(current, queue, wait);
      return;
    }
    const rest = queue.filter(valid);
    if (reason !== "error" && repeat === "all" && current && recording) rest.push(current);
    const head = rest.shift();
    if (head)
      select(
        head,
        rest,
        wait,
        recording && current && reason !== "error" ? [...history, current] : history,
      );
    else {
      setPlay(false);
      setDelay(0);
      update({ queue: [] });
    }
  }
  function previous() {
    const list = history.filter(valid);
    const last = list.pop();
    if (last)
      select(last, current && recording ? [current, ...queue].slice(0, 2000) : queue, 0, list);
  }
  function remove(id?: number) {
    if (!id) {
      setSession(empty);
      setPlay(false);
      setDelay(0);
      return;
    }
    const keep = (e: Entry) => e.id !== id;
    const rest = queue.filter(keep);
    const active = current?.id === id;
    update({
      queue: rest,
      current: active ? null : current,
      favorites: session.favorites.filter(keep),
      history: history.filter(keep),
      playlists: session.playlists.map((p) => ({ ...p, songs: p.songs.filter(keep) })),
    });
    if (active) {
      setPlay(false);
      setDelay(0);
    }
  }
  return {
    session,
    ready,
    recording,
    next,
    find,
    update,
    append,
    now,
    advance,
    previous,
    remove,
    turn,
    playing: play && !delay,
    delay,
    toggle: () => {
      setDelay(0);
      setPlay(!play || !!delay);
    },
    pause: () => {
      setPlay(false);
      setDelay(0);
    },
    failure,
    retry: () => (ready ? setRetry((i) => i + 1) : location.reload()),
  };
}
export type Playback = ReturnType<typeof usePlayback>;
