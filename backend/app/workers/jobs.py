import asyncio
import os
from collections import defaultdict

from sqlalchemy import delete, select

from ..database import SessionLocal
from ..models import ProcessingJob, utcnow
from ..schemas import JobRead
from .pipeline import RecordingPipeline


class JobManager:
    def __init__(self, pipeline: RecordingPipeline | None = None) -> None:
        self._queue: asyncio.Queue[int] = asyncio.Queue()
        self._queued_jobs: set[int] = set()
        self._active_jobs: set[int] = set()
        self._subscribers: dict[int, set[asyncio.Queue[dict]]] = defaultdict(set)
        self._loop = None
        self._workers: list[asyncio.Task] = []
        self._preparing: dict[int, int] = {}
        self.pipeline = pipeline or RecordingPipeline()

    async def start(self) -> None:
        if self._workers:
            return
        self._loop = asyncio.get_running_loop()
        slots = 1 if os.getenv("KARAOKE_PIPELINE_SLOTS") == "1" else 2
        self._workers = [asyncio.create_task(self._run()) for _ in range(slots)]
        with SessionLocal() as db:
            ids = db.scalars(
                select(ProcessingJob.id).where(ProcessingJob.status.in_(("pending", "running")))
            ).all()
        for job_id in ids:
            self._queued_jobs.add(job_id)
            self._queue.put_nowait(job_id)

    async def stop(self) -> None:
        for worker in self._workers:
            worker.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()
        self._queued_jobs.clear()
        self._active_jobs.clear()
        await self.pipeline.close()

    async def enqueue(self, job_id: int) -> None:
        if job_id in self._queued_jobs or job_id in self._active_jobs:
            return
        self._queued_jobs.add(job_id)
        await self._queue.put(job_id)

    @property
    def processing(self) -> bool:
        return bool(self._active_jobs or self._queued_jobs)

    def has_active_recording(self, recording_id: int) -> bool:
        return recording_id in self._preparing.values()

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
                await abort(job_id)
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
            job.metrics = None
            job.started_at = None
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
        statement = statement.where(ProcessingJob.id.not_in(list(self._active_jobs)))
        with SessionLocal() as db:
            result = db.execute(statement)
            db.commit()
            return result.rowcount or 0

    async def _run(self) -> None:
        while True:
            job_id = await self._queue.get()
            if job_id not in self._queued_jobs or job_id in self._active_jobs:
                self._queue.task_done()
                continue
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
                    if self.has_active_recording(job.recording_id):
                        self._update(
                            job_id,
                            status="failed",
                            current_stage="failed",
                            error_message="Another job is processing this recording",
                        )
                        continue
                    self._preparing[job_id] = job.recording_id
                    await self.pipeline.run(
                        job_id,
                        job.recording_id,
                        self._update,
                        lambda jid=job_id: self._cancel_requested(jid),
                    )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._update(
                    job_id, status="failed", current_stage="failed", error_message=str(exc)
                )
            finally:
                self._preparing.pop(job_id, None)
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
            return job is None or job.cancel_requested

    def _update(self, job_id: int, **changes: object) -> None:
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            if job is None:
                return
            if job.status == "cancelled" and changes.get("status") != "cancelled":
                return
            if changes.get("current_stage") == "validating_recording":
                job.started_at = utcnow()
                job.metrics = None
            for key, value in changes.items():
                setattr(job, key, value)
            db.commit()
            payload = JobRead.model_validate(job).model_dump(mode="json")
        self._broadcast(job_id, payload)

    def _broadcast(self, job_id: int, payload: dict) -> None:
        # Acquisition callbacks run on a worker thread.
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._deliver, job_id, payload)

    def _deliver(self, job_id, payload):
        for queue in list(self._subscribers.get(job_id, ())):
            queue.put_nowait(payload)
