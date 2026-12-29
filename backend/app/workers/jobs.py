import asyncio
from collections import defaultdict
from contextlib import suppress

from sqlalchemy import delete, select

from ..database import SessionLocal
from ..models import ProcessingJob
from ..schemas import JobRead
from .pipeline import RecordingPipeline


class JobManager:
    def __init__(self, pipeline: RecordingPipeline | None = None) -> None:
        self._queue: asyncio.Queue[int] = asyncio.Queue()
        self._queued_jobs: set[int] = set()
        self._active_jobs: set[int] = set()
        self._subscribers: dict[int, set[asyncio.Queue[dict]]] = defaultdict(set)
        self._worker: asyncio.Task | None = None
        self.pipeline = pipeline or RecordingPipeline()

    async def start(self) -> None:
        if self._worker is not None:
            return
        self._worker = asyncio.create_task(self._run())
        with SessionLocal() as db:
            ids = db.scalars(
                select(ProcessingJob.id).where(
                    ProcessingJob.status.in_(("pending", "running"))
                )
            ).all()
        for job_id in ids:
            self._queued_jobs.add(job_id)
            self._queue.put_nowait(job_id)

    async def stop(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            with suppress(asyncio.CancelledError):
                await self._worker
            self._worker = None
        self._queued_jobs.clear()
        self._active_jobs.clear()
        await self.pipeline.close()

    async def enqueue(self, job_id: int) -> None:
        if job_id in self._queued_jobs or job_id in self._active_jobs:
            return
        self._queued_jobs.add(job_id)
        await self._queue.put(job_id)

    def has_active_recording(self, recording_id: int) -> bool:
        for job_id in list(self._active_jobs):
            job = self.get_job(job_id)
            if (
                job
                and job.recording_id == recording_id
                and job.status in {"pending", "running"}
            ):
                return True
        return False

    def subscribe(self, job_id: int) -> asyncio.Queue[dict]:
        queue: asyncio.Queue[dict] = asyncio.Queue()
        self._subscribers[job_id].add(queue)
        return queue

    def unsubscribe(self, job_id: int, queue: asyncio.Queue[dict]) -> None:
        self._subscribers[job_id].discard(queue)
        if not self._subscribers[job_id]:
            self._subscribers.pop(job_id, None)

    def get_job(self, job_id: int) -> JobRead | None:
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            return JobRead.model_validate(job) if job else None

    def request_cancel(self, job_id: int) -> JobRead | None:
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            if job is None:
                return None
            if job.status not in {"pending", "running"}:
                return JobRead.model_validate(job)
            job.cancel_requested = True
            job.status = "cancelled"
            job.current_stage = "cancelled"
            job.error_message = "Cancelled by user"
            db.commit()
            payload = JobRead.model_validate(job).model_dump(mode="json")
        self._broadcast(job_id, payload)
        return JobRead.model_validate(job)

    async def cancel(self, job_id: int) -> JobRead | None:
        cancelled = self.request_cancel(job_id)
        if cancelled is None:
            return None
        if job_id in self._active_jobs:
            abort = getattr(self.pipeline, "abort", None)
            if abort is not None:
                await abort()
        self._queued_jobs.discard(job_id)
        return cancelled

    async def retry(self, job_id: int) -> JobRead | None:
        if job_id in self._queued_jobs or job_id in self._active_jobs:
            raise ValueError("Job is still queued or stopping")
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            if job is None:
                return None
            if job.status not in {"failed", "cancelled"}:
                raise ValueError("Only failed or cancelled jobs can be retried")
            if job.recording_id is not None:
                active = db.scalar(
                    select(ProcessingJob.id).where(
                        ProcessingJob.recording_id == job.recording_id,
                        ProcessingJob.id != job.id,
                        ProcessingJob.status.in_(("pending", "running")),
                    )
                )
                if active is not None or self.has_active_recording(job.recording_id):
                    raise ValueError("Another job is already active for this recording")
            job.status = "pending"
            job.current_stage = "queued"
            job.progress = 0
            job.error_message = None
            job.cancel_requested = False
            db.commit()
            payload = JobRead.model_validate(job).model_dump(mode="json")
        self._broadcast(job_id, payload)
        await self.enqueue(job_id)
        return JobRead.model_validate(job)

    def clear_finished(self) -> int:
        statement = delete(ProcessingJob).where(
            ProcessingJob.status.in_(("completed", "failed", "cancelled"))
        )
        with SessionLocal() as db:
            result = db.execute(statement)
            db.commit()
            return result.rowcount or 0

    async def _run(self) -> None:
        while True:
            job_id = await self._queue.get()
            self._queued_jobs.discard(job_id)
            self._active_jobs.add(job_id)
            try:
                job = self.get_job(job_id)
                if job is None or job.status in {"completed", "failed", "cancelled"}:
                    continue
                if job.cancel_requested:
                    self.request_cancel(job_id)
                    continue
                if job.recording_id is None:
                    await self._process_placeholder(job_id)
                else:
                    await self.pipeline.run(
                        job_id,
                        job.recording_id,
                        self._update,
                        lambda: self._cancel_requested(job_id),
                    )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._update(job_id, status="failed", current_stage="failed", error_message=str(exc))
            finally:
                self._active_jobs.discard(job_id)
                self._queue.task_done()

    async def _process_placeholder(self, job_id: int) -> None:
        # shortcut: legacy local-only job; recording jobs use RecordingPipeline
        await asyncio.sleep(0.05)
        job = self.get_job(job_id)
        if job is None or job.status == "cancelled":
            return
        self._update(job_id, status="running", current_stage="preparing", progress=25)
        await asyncio.sleep(0.05)
        if self._cancel_requested(job_id):
            self.request_cancel(job_id)
            return
        self._update(
            job_id,
            status="completed",
            current_stage="completed",
            progress=100,
            error_message=None,
        )

    def _cancel_requested(self, job_id: int) -> bool:
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            return bool(job and job.cancel_requested)

    def _update(self, job_id: int, **changes: object) -> None:
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            if job is None:
                return
            if job.status == "cancelled" and changes.get("status") != "cancelled":
                return
            for key, value in changes.items():
                setattr(job, key, value)
            db.commit()
            payload = JobRead.model_validate(job).model_dump(mode="json")
        self._broadcast(job_id, payload)

    def _broadcast(self, job_id: int, payload: dict) -> None:
        for queue in list(self._subscribers[job_id]):
            queue.put_nowait(payload)
