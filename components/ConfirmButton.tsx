"use client";

import { useEffect, useState } from "react";
import { TrashIcon } from "./Icons";

interface ConfirmButtonProps {
  label: string;
  confirmLabel?: string;
  busyLabel?: string;
  busy?: boolean;
  disabled?: boolean;
  onConfirm: () => void | Promise<void>;
  variant?: "ghost" | "danger";
  iconOnly?: boolean;
  title?: string;
  ariaLabel?: string;
}

export default function ConfirmButton({
  label,
  confirmLabel = "Confirm?",
  busyLabel = "Working…",
  busy = false,
  disabled = false,
  onConfirm,
  variant = "ghost",
  iconOnly = false,
  title,
  ariaLabel,
}: ConfirmButtonProps) {
  const [armed, setArmed] = useState(false);

  useEffect(() => {
    if (!armed) return;
    const timer = window.setTimeout(() => setArmed(false), 4500);
    return () => window.clearTimeout(timer);
  }, [armed]);

  useEffect(() => {
    if (disabled || busy) setArmed(false);
  }, [disabled, busy]);

  function handleClick() {
    if (busy || disabled) return;
    if (!armed) {
      setArmed(true);
      return;
    }
    setArmed(false);
    void onConfirm();
  }

  const showLabel = !iconOnly || armed || busy;

  return (
    <div className="confirm-control">
      <button
        type="button"
        className={
          armed
            ? "btn btn-danger btn-xs"
            : iconOnly
              ? "icon-btn icon-btn-sm icon-btn-danger"
              : variant === "danger"
                ? "btn btn-danger-outline btn-sm"
                : "btn btn-ghost btn-sm"
        }
        disabled={disabled || busy}
        title={title ?? (iconOnly ? label : undefined)}
        aria-label={ariaLabel ?? (iconOnly && !armed ? label : undefined)}
        onClick={handleClick}
      >
        <TrashIcon size={14} />
        {showLabel && <span>{busy ? busyLabel : armed ? confirmLabel : label}</span>}
      </button>
      {armed && !busy && (
        <button
          type="button"
          className="btn btn-text btn-xs"
          onClick={() => setArmed(false)}
        >
          Keep
        </button>
      )}
    </div>
  );
}
