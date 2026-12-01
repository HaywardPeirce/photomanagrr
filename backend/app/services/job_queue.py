import asyncio
import json
import time
import traceback
from collections.abc import Awaitable, Callable

import structlog
from sqlalchemy.orm import Session as DBSession

from app.db.session import SessionLocal
from app.db.utcnow import utcnow
from app.logging_setup import get_logger, request_shutdown
from app.models import Job
from app.services.activity import record_activity
from app.services.error_hints import describe_error

logger = get_logger(__name__)


class JobContext:
    """Handed to job handlers. Wraps a job's own DB session (not request-scoped)
    plus small helpers for reporting progress/log lines back to the jobs table,
    which is the durable, queryable record of what happened -- the in-process
    asyncio.Queue itself does not survive a restart."""

    def __init__(self, job_id: int, db: DBSession):
        self.job_id = job_id
        self.db = db
        # Set by mark_partial(): the job finishes as 'partial', not 'done'.
        self.partial = False

    @property
    def trigger(self) -> str:
        return self.job.trigger

    @property
    def job(self) -> Job:
        job = self.db.get(Job, self.job_id)
        if job is None:
            raise RuntimeError(f"Job {self.job_id} vanished mid-run")
        return job

    @property
    def params(self) -> dict:
        raw = self.job.params_json
        return json.loads(raw) if raw else {}

    def log(self, text: str) -> None:
        job = self.job
        job.log_text = f"{job.log_text}{text}\n"
        self.db.commit()
        logger.debug("job log", text=text)

    def set_progress(self, current: int, total: int, current_item: str | None = None) -> None:
        job = self.job
        job.progress_current = current
        job.progress_total = total
        job.current_item = current_item
        self.db.commit()

    def set_summary(self, summary: str) -> None:
        self.job.summary = summary
        self.db.commit()

    def mark_partial(self) -> None:
        """Some items in the batch failed: the job ends as 'partial', since
        partial success isn't success (logging/ingest-pipelines.md rule 4)."""
        self.partial = True


ACTIVE_STATUSES = ("queued", "running")

_JOB_LABELS = {
    "scan": "Library scan",
    "import_convert": "Import conversion",
    "convert": "Conversion",
    "edit_render": "Edit",
    "album_export": "Plex album export",
    "purge_derivatives": "Derivative purge",
    "thumbnail_regen": "Thumbnail regeneration",
    "activity_cleanup": "Activity cleanup",
    "metadata_sync": "Metadata update",
    "folder_album_sync": "Folder album sync",
}


def job_label(job_type: str) -> str:
    return _JOB_LABELS.get(job_type, job_type)


JobHandler = Callable[[JobContext], Awaitable[None]]

_handlers: dict[str, JobHandler] = {}

# Created fresh in start_worker() (which always runs from within the app's
# lifespan, i.e. on the actual running event loop) rather than at module
# import time -- an asyncio.Queue/loop pair created before any loop exists
# silently breaks across repeated startup/shutdown cycles. _loop is kept
# alongside it so enqueue_job() (called from FastAPI's sync route handlers,
# which run in a worker thread, not the event loop thread) can safely hand
# off to the queue via call_soon_threadsafe instead of touching it directly
# from another thread.
_queue: asyncio.Queue[int] | None = None
_loop: asyncio.AbstractEventLoop | None = None
_worker_task: asyncio.Task | None = None


def register_handler(job_type: str, handler: JobHandler) -> None:
    _handlers[job_type] = handler


def enqueue_job(
    db: DBSession,
    job_type: str,
    target_type: str | None = None,
    target_id: int | None = None,
    params: dict | None = None,
    dedupe: bool = False,
    trigger: str = "manual",
) -> Job:
    """dedupe=True makes this idempotent per (type, target): if a matching job
    is already queued or running, that job is returned instead of a second
    one being queued. Used for whole-scope operations (scan a root, purge,
    regenerate) where a repeat click or a second tab should attach to the
    run in progress -- not for per-request work like edits, where each
    request carries its own params.

    trigger is 'manual' for a user action and 'auto' for the scheduler or a
    job chained from another; both run the same handler."""
    if dedupe:
        existing = (
            db.query(Job)
            .filter(
                Job.type == job_type,
                Job.target_type == target_type,
                Job.target_id == target_id,
                Job.status.in_(ACTIVE_STATUSES),
            )
            .order_by(Job.created_at)
            .first()
        )
        if existing is not None:
            logger.info("job already active", job=job_type, jobId=existing.id)
            return existing

    job = Job(
        type=job_type,
        status="queued",
        target_type=target_type,
        target_id=target_id,
        params_json=json.dumps(params) if params is not None else None,
        trigger=trigger,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    if _loop is not None and _queue is not None:
        _loop.call_soon_threadsafe(_queue.put_nowait, job.id)
    else:
        logger.error("job queued but worker not running", job=job.type, jobId=job.id)
    return job


async def _run_job(job_id: int) -> None:
    db = SessionLocal()
    try:
        job = db.get(Job, job_id)
        if job is None:
            return
        with structlog.contextvars.bound_contextvars(job=job.type, jobId=job_id):
            await _run_bound_job(db, job)
    finally:
        db.close()


async def _run_bound_job(db: DBSession, job: Job) -> None:
    job_id = job.id
    start = time.perf_counter()

    def duration_ms() -> float:
        return round((time.perf_counter() - start) * 1000, 1)

    job.status = "running"
    job.started_at = utcnow()
    db.commit()
    logger.debug("job started", targetType=job.target_type, targetId=job.target_id)

    handler = _handlers.get(job.type)
    if handler is None:
        job.status = "failed"
        job.error_text = f"No handler registered for job type '{job.type}'"
        job.finished_at = utcnow()
        db.commit()
        logger.error("no handler registered for job type")
        return

    ctx = JobContext(job_id, db)
    try:
        await handler(ctx)
    except Exception as exc:
        db.rollback()
        job = db.get(Job, job_id)
        job.status = "failed"
        job.error_text = f"{exc}\n\n{traceback.format_exc()}"
        job.current_item = None
        job.finished_at = utcnow()
        db.commit()
        logger.exception("job failed", durationMs=duration_ms())
        record_activity(
            db,
            "job_failed",
            f"{job_label(job.type)} failed: {describe_error(exc)}",
            entity=("job", job_id),
            data={"jobType": job.type, "trigger": job.trigger, "runId": job_id},
        )
        return

    job = db.get(Job, job_id)
    job.status = "partial" if ctx.partial else "done"
    if job.progress_total:
        job.progress_current = job.progress_total
    job.current_item = None
    job.finished_at = utcnow()
    db.commit()
    logger.info("job done", status=job.status, durationMs=duration_ms())


async def _worker_loop(queue: asyncio.Queue[int]) -> None:
    while True:
        job_id = await queue.get()
        try:
            await _run_job(job_id)
        finally:
            queue.task_done()


def start_worker() -> None:
    global _worker_task, _queue, _loop
    _loop = asyncio.get_running_loop()
    _queue = asyncio.Queue()
    _worker_task = asyncio.create_task(_worker_loop(_queue))
    _worker_task.add_done_callback(_on_worker_exit)


def _on_worker_exit(task: asyncio.Task) -> None:
    """_run_job handles job failures itself, so the worker only dies on a
    bug in the queue machinery. With no worker every new job would sit at
    'queued' forever -- restart the process rather than limp along."""
    # stop_worker() detaches the task before cancelling it, so anything that
    # surfaces after that (e.g. db.close() failing mid-cancel) is shutdown
    # noise, not a crash.
    if task is not _worker_task or task.cancelled():
        return
    exc = task.exception()
    if exc is None:
        return
    logger.critical("job worker crashed", exc_info=exc)
    request_shutdown()


def stop_worker() -> None:
    global _worker_task, _queue, _loop
    if _worker_task is not None:
        _worker_task.cancel()
    _worker_task = None
    _queue = None
    _loop = None


def reset_interrupted_jobs(db: DBSession) -> None:
    """The in-process queue never survives a restart -- be honest about that in
    the UI rather than leaving stale 'running'/'queued' rows that never finish."""
    stale = db.query(Job).filter(Job.status.in_(ACTIVE_STATUSES)).all()
    for job in stale:
        job.status = "interrupted"
        job.error_text = "Server restarted while this job was in progress."
        job.current_item = None
        job.finished_at = utcnow()
    db.commit()
