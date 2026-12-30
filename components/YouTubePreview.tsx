"use client";

import { useRef, useState } from "react";
import { PlayIcon, XIcon } from "./Icons";

type Props = {
  url: string | null;
  title: string;
  pause: () => void;
  small?: boolean;
};

// The API normalizes both saved links and search results to canonical watch URLs.
export default function YouTubePreview({ url, title, pause, small }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const id = url?.match(/^https:\/\/www\.youtube\.com\/watch\?v=([\w-]{11})$/)?.[1];
  if (!id || !url) return null;
  return (
    <>
      <button
        type="button"
        className={"btn btn-secondary " + (small ? "btn-xs" : "btn-sm")}
        aria-label={"Watch on YouTube · " + title}
        aria-haspopup="dialog"
        onClick={() => {
          pause();
          dialog.current?.showModal();
          setOpen(true);
        }}
      >
        <PlayIcon size={12} /> YouTube
      </button>
      <dialog
        className="youtube-preview"
        ref={dialog}
        aria-label={"YouTube · " + title}
        onClose={() => setOpen(false)}
      >
        <header>
          <strong>{title}</strong>
          <button
            className="icon-btn"
            type="button"
            aria-label="Close video"
            onClick={() => dialog.current?.close()}
          >
            <XIcon size={18} />
          </button>
        </header>
        {open && (
          <iframe
            title={"YouTube · " + title}
            src={"https://www.youtube-nocookie.com/embed/" + id}
            allow="encrypted-media; picture-in-picture; fullscreen"
            referrerPolicy="strict-origin-when-cross-origin"
            allowFullScreen
          />
        )}
        <footer>
          <span>Original video · Karaoke paused</span>
          <a href={url} target="_blank" rel="noopener">Open on YouTube ↗</a>
        </footer>
      </dialog>
    </>
  );
}
