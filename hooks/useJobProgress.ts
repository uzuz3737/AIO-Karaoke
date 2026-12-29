"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { isJobActive } from "../lib/format";
import type { ProcessingJob } from "../types";

export type SocketState = "idle" | "connecting" | "live" | "offline";

export function useJobProgress(job: ProcessingJob, onCompleted?: (job: ProcessingJob) => void) {
  const [current, setCurrent] = useState<ProcessingJob>(job);
  const [socketState, setSocketState] = useState<SocketState>(
    isJobActive(job) ? "connecting" : "idle",
  );

  useEffect(() => {
    setCurrent(job);
  }, [job]);

  const callback = useRef(onCompleted);
  useEffect(() => {
    callback.current = onCompleted;
  }, [onCompleted]);
  const active = isJobActive(current);

  useEffect(() => {
    if (!active) {
      setSocketState("idle");
      return;
    }

    let disposed = false;
    setSocketState("connecting");
    const socket = new WebSocket(api.jobProgressWsUrl(job.id));

    socket.onopen = () => {
      if (!disposed) setSocketState("live");
    };

    socket.onmessage = (event) => {
      if (disposed) return;
      try {
        const next = JSON.parse(event.data) as ProcessingJob;
        setCurrent(next);
        if (next.status === "completed") {
          callback.current?.(next);
        }
      } catch {
        // Ignore malformed payloads
      }
    };

    socket.onclose = () => {
      if (!disposed) setSocketState("offline");
    };

    socket.onerror = () => {
      if (!disposed) setSocketState("offline");
    };

    return () => {
      disposed = true;
      socket.close();
    };
  }, [job.id, active]);

  return { job: current, socketState };
}
