import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import ProcessingJob, Recording
from ..schemas import JobCreate, JobRead
from ..workers.jobs import JobManager

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.post("", response_model=JobRead, status_code=202)
async def create_job(
    payload: JobCreate, request: Request, db: Session = Depends(get_db)
) -> ProcessingJob:
    if request.app.state.components.busy:
        raise HTTPException(409, "Wait for component maintenance to finish.")
    manager: JobManager = request.app.state.job_manager
    if payload.recording_id is not None:
        if db.get(Recording, payload.recording_id) is None:
            raise HTTPException(status_code=404, detail="Recording not found")
        active = db.scalar(
            select(ProcessingJob.id).where(
                ProcessingJob.recording_id == payload.recording_id,
                ProcessingJob.status.in_(("pending", "running")),
            )
        )
        if active is not None or manager.has_active_recording(payload.recording_id):
            raise HTTPException(status_code=409, detail="Recording already has an active job")
    job = ProcessingJob(recording_id=payload.recording_id)
    db.add(job)
    db.commit()
    db.refresh(job)
    await manager.enqueue(job.id)
    return job


@router.get("", response_model=list[JobRead])
def list_jobs(db: Session = Depends(get_db)) -> list[ProcessingJob]:
    return list(db.scalars(select(ProcessingJob).order_by(ProcessingJob.created_at.desc())))


@router.delete("/finished")
def clear_finished_jobs(confirm: bool, request: Request) -> dict[str, int]:
    if not confirm:
        raise HTTPException(status_code=400, detail="Confirmation required")
    manager: JobManager = request.app.state.job_manager
    return {"cleared": manager.clear_finished()}


@router.get("/{job_id}", response_model=JobRead)
def get_job(job_id: int, db: Session = Depends(get_db)) -> ProcessingJob:
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.post("/{job_id}/cancel", response_model=JobRead)
async def cancel_job(job_id: int, request: Request) -> JobRead:
    manager: JobManager = request.app.state.job_manager
    job = manager.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status not in {"pending", "running"}:
        raise HTTPException(status_code=409, detail="Job is already finished")
    cancelled = await manager.cancel(job_id)
    if cancelled is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return cancelled


@router.post("/{job_id}/retry", response_model=JobRead)
async def retry_job(job_id: int, request: Request) -> JobRead:
    if request.app.state.components.busy:
        raise HTTPException(409, "Wait for component maintenance to finish.")
    manager: JobManager = request.app.state.job_manager
    try:
        job = await manager.retry(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.websocket("/{job_id}/progress")
async def job_progress(websocket: WebSocket, job_id: int) -> None:
    manager: JobManager = websocket.app.state.job_manager
    await websocket.accept()
    queue = manager.subscribe(job_id)
    receive_task: asyncio.Task | None = None
    update_task: asyncio.Task | None = None

    async def wait_for_disconnect() -> None:
        while True:
            await websocket.receive_text()

    try:
        initial = manager.get_job(job_id)
        if initial is None:
            await websocket.close(code=4404)
            return
        await websocket.send_json(initial.model_dump(mode="json"))
        receive_task = asyncio.create_task(wait_for_disconnect())
        update_task = asyncio.create_task(queue.get())
        while True:
            done, _ = await asyncio.wait(
                (receive_task, update_task), return_when=asyncio.FIRST_COMPLETED
            )
            if receive_task in done:
                receive_task.result()
            if update_task in done:
                await websocket.send_json(update_task.result())
                update_task = asyncio.create_task(queue.get())
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        tasks = [task for task in (receive_task, update_task) if task is not None]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        manager.unsubscribe(job_id, queue)
