"""Structured progress for the component installer. Terminal runs need no status file."""

import json
import os
from pathlib import Path


def report(
    phase: str, *, asset: str | None = None, downloaded: int | None = None,
    total: int | None = None, manager: str | None = None, **details,
) -> None:
    destination = os.getenv("KARAOKE_COMPONENT_PROGRESS")
    if not destination:
        return
    path = Path(destination)
    temporary = path.with_suffix(".tmp")
    try:
        temporary.write_text(json.dumps({
            "phase": phase, "asset": asset, "downloaded": downloaded,
            "total": total, "manager": manager, **details,
        }), encoding="utf-8")
        temporary.replace(path)
    except OSError:
        # A status write should never interrupt installing a component.
        pass
