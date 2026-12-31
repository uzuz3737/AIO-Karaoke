from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..database import SessionLocal
from ..models import ProcessingJob
from ..services.components import setup_marker, status_rows
from ..services.storage import atomic_write_json

router = APIRouter(prefix="/api/components", tags=["components"])


class ChangeComponents(BaseModel):
    action: Literal["install", "remove"]
    components: list[Literal["media", "uvr", "uvr-cuda", "asr", "asr-cuda", "qwen", "mfa"]] = Field(min_length=1, max_length=7)


def require_studio_origin(request: Request):
    origin = request.headers.get("origin")
    host = request.headers.get("host", "").lower()
    if origin:
        try:
            parsed = urlsplit(origin)
        except ValueError as exc:
            raise HTTPException(403, "Invalid studio origin.") from exc
        development = (
            parsed.netloc in ("localhost:3000", "127.0.0.1:3000")
            and request.client is not None
            and request.client.host in ("127.0.0.1", "::1")
        )
        if parsed.scheme not in ("http", "https") or not (parsed.netloc.lower() == host or development):
            raise HTTPException(403, "Open component management from the studio itself.")
    elif request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Open component management from the studio itself.")


@router.get("")
async def list_components(request: Request):
    return request.app.state.components.status()


@router.put("/setup")
async def finish_setup(request: Request):
    require_studio_origin(request)
    if request.app.state.components.busy:
        raise HTTPException(409, "Wait for setup to finish.")
    atomic_write_json(setup_marker(), {"completed": True})
    return {"initialized": True}


@router.post("/operations", status_code=202)
async def change_components(payload: ChangeComponents, request: Request):
    require_studio_origin(request)
    manager = request.app.state.components
    with SessionLocal() as db:
        active = db.scalar(select(ProcessingJob.id).where(
            ProcessingJob.status.in_(("pending", "running")),
        ).limit(1))
    if active is not None or request.app.state.job_manager.processing:
        raise HTTPException(409, "Wait for processing and transcription jobs to finish.")
    rows = {row["id"]: row for row in status_rows()}
    selection = list(dict.fromkeys(payload.components))
    for key in selection:
        row = rows[key]
        if payload.action == "install" and not row["supported"]:
            raise HTTPException(409, f"Automatic installation is unavailable for {key} on this host.")
        if payload.action == "remove" and not row["managed"]:
            raise HTTPException(409, f"There is no project-managed {key} copy to remove.")
    try:
        manager.launch(payload.action, selection)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return manager.status()
