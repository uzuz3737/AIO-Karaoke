import { useState } from "react";
import { requestJson } from "../lib/api";
import type { Recording } from "../types";
import Modal from "./Modal";

export default function ImportLocal({
  close,
  done,
}: {
  close: () => void;
  done: (r: Recording) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <Modal
      title="Import local file"
      close={() => {
        if (!busy) close();
      }}
    >
      <p>
        Enter the full path to a file on the computer running AIO Karaoke. The original stays in
        place.
      </p>
      <form
        className="settings-form"
        onSubmit={async (e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          const path = String(form.get("path")).trim();
          const title =
            String(form.get("title")).trim() ||
            path
              .split(/[\\/]/)
              .pop()
              ?.replace(/\.[^.]+$/, "");
          setBusy(true);
          try {
            done(
              await requestJson<Recording>(
                "/api/recordings",
                {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({
                    title,
                    artist: String(form.get("artist")).trim(),
                    local_audio_path: path,
                  }),
                },
                "Check the file path and song title.",
              ),
            );
          } catch (err) {
            setBusy(false);
            setError(err instanceof Error ? err.message : "Could not import file.");
          }
        }}
      >
        <label>
          File path
          <input
            required
            name="path"
            className="text-input"
            placeholder="/home/me/Music/song.wav"
          />
        </label>
        <label>
          Title
          <input name="title" className="text-input" maxLength={255} placeholder="Use file name" />
        </label>
        <label>
          Artist
          <input name="artist" className="text-input" maxLength={255} placeholder="Optional" />
        </label>
        {error && <div role="alert">{error}</div>}
        <button className="btn btn-primary" disabled={busy}>
          {busy ? "Importing…" : "Add to library"}
        </button>
      </form>
    </Modal>
  );
}
