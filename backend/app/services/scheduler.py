"""Runs the app's scheduled tasks (logging requirements section 4).

Each task queues ordinary jobs through job_queue with trigger='auto', so a
scheduled run looks exactly like a manual one in Jobs and the activity log.
The scheduler waits for those jobs to finish and records the task's last
run, status, error and duration in scheduled_tasks."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session as DBSession

from app.db.session import SessionLocal
from app.db.utcnow import utcnow
from app.logging_setup import get_logger
from app.models import Job, LibraryRoot, ScheduledTaskRun
from app.services import job_queue, settings_service

logger = get_logger(__name__)

_CHECK_INTERVAL_SECONDS = 30
_JOB_POLL_SECONDS = 2


@dataclass(frozen=True)
class ScheduledTask:
    key: str
    label: str
    description: str
    # Daily, at this local (TZ) time.
    hour: int
    minute: int
    is_enabled: Callable[[DBSession], bool]
    # Queues the task's job(s) and returns their ids.
    start: Callable[[DBSession, str], list[int]]

    @property
    def schedule(self) -> str:
        return f"Daily at {self.hour:02d}:{self.minute:02d}"


def _start_activity_cleanup(db: DBSession, trigger: str) -> list[int]:
    return [job_queue.enqueue_job(db, "activity_cleanup", dedupe=True, trigger=trigger).id]


def _start_rescan(db: DBSession, trigger: str) -> list[int]:
    roots = db.query(LibraryRoot).filter(LibraryRoot.enabled).order_by(LibraryRoot.id).all()
    return [
        job_queue.enqueue_job(
            db,
            "scan",
            target_type="library_root",
            target_id=root.id,
            dedupe=True,
            trigger=trigger,
        ).id
        for root in roots
    ]


TASKS = [
    ScheduledTask(
        key="nightly_rescan",
        label="Nightly library rescan",
        description="Scans every enabled library folder for new, changed and missing files.",
        hour=3,
        minute=0,
        is_enabled=lambda db: settings_service.get_app_settings(db).nightly_rescan_enabled,
        start=_start_rescan,
    ),
    ScheduledTask(
        key="activity_cleanup",
        label="Activity cleanup",
        description="Deletes activity older than the number of days set below, then compacts the database.",
        hour=3,
        minute=30,
        is_enabled=lambda db: True,
        start=_start_activity_cleanup,
    ),
]
TASKS_BY_KEY = {task.key: task for task in TASKS}

_loop_task: asyncio.Task | None = None
_running: dict[str, asyncio.Task] = {}
_next_run: dict[str, datetime] = {}


def next_run_after(now: datetime, task: ScheduledTask) -> datetime:
    """The next local time the task is due, strictly after `now` (aware)."""
    candidate = now.replace(hour=task.hour, minute=task.minute, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    return candidate


def _local_now() -> datetime:
    return datetime.now().astimezone()


def is_running(key: str) -> bool:
    task = _running.get(key)
    return task is not None and not task.done()


def next_run_local(key: str) -> str | None:
    """Server-local, as the schedule is written ("Mon 30 Nov, 03:30 MST") --
    the browser's own time zone rules can disagree with the server's."""
    when = _next_run.get(key)
    return when.strftime("%a %d %b, %H:%M %Z") if when else None


def next_run_utc(key: str) -> datetime | None:
    """Naive UTC, like every other timestamp the API returns."""
    when = _next_run.get(key)
    return when.astimezone(UTC).replace(tzinfo=None) if when else None


def _finished_status(jobs: list[Job]) -> tuple[str, str | None]:
    failed = [j for j in jobs if j.status in ("failed", "interrupted")]
    if failed:
        error = (failed[0].error_text or failed[0].status).split("\n")[0]
        return "failed", error
    if any(j.status == "partial" for j in jobs):
        return "partial", next((j.summary for j in jobs if j.status == "partial"), None)
    return "done", None


async def run_task(task: ScheduledTask, trigger: str) -> None:
    """One run: queue the jobs, wait for them, record how it went. Skipped
    when an automatic run finds the task disabled, or a run is in progress."""
    db = SessionLocal()
    try:
        if trigger == "auto" and not task.is_enabled(db):
            logger.debug("scheduled task disabled", task=task.key)
            return
        row = db.get(ScheduledTaskRun, task.key) or ScheduledTaskRun(key=task.key)
        row.last_run_at = utcnow()
        row.last_status = "running"
        row.last_error = None
        db.add(row)
        db.commit()
        started = time.perf_counter()
        logger.info("scheduled task started", task=task.key, trigger=trigger)
        job_ids: list[int] = []
        try:
            job_ids = task.start(db, trigger)
            row.last_job_ids = ",".join(str(i) for i in job_ids)
            db.commit()
            while True:
                db.expire_all()
                jobs = db.query(Job).filter(Job.id.in_(job_ids)).all()
                if all(j.status not in job_queue.ACTIVE_STATUSES for j in jobs):
                    break
                await asyncio.sleep(_JOB_POLL_SECONDS)
            status, error = _finished_status(jobs)
        except Exception as exc:  # recorded as the task's status
            db.rollback()
            logger.exception("scheduled task crashed", task=task.key)
            status, error = "failed", str(exc)
        row = db.get(ScheduledTaskRun, task.key)
        row.last_status = status
        row.last_error = error
        row.last_duration_ms = round((time.perf_counter() - started) * 1000, 1)
        db.commit()
        log = logger.info if status == "done" else logger.warning
        log(
            "scheduled task finished",
            task=task.key,
            status=status,
            jobCount=len(job_ids),
            durationMs=row.last_duration_ms,
        )
    finally:
        db.close()


def trigger_now(key: str, trigger: str = "manual") -> bool:
    """Starts a run in the background. False if one is already running."""
    if is_running(key):
        return False
    task = TASKS_BY_KEY[key]
    _running[key] = asyncio.get_running_loop().create_task(run_task(task, trigger))
    return True


async def _scheduler_loop() -> None:
    while True:
        await asyncio.sleep(_CHECK_INTERVAL_SECONDS)
        now = _local_now()
        for task in TASKS:
            if now >= _next_run[task.key]:
                _next_run[task.key] = next_run_after(now, task)
                if not is_running(task.key):
                    trigger_now(task.key, trigger="auto")


def start() -> None:
    global _loop_task
    now = _local_now()
    for task in TASKS:
        _next_run[task.key] = next_run_after(now, task)
    _loop_task = asyncio.create_task(_scheduler_loop())
    logger.info(
        "scheduler started",
        tasks={task.key: task.schedule for task in TASKS},
        timezone=str(_local_now().tzinfo),
    )


def stop() -> None:
    global _loop_task
    if _loop_task is not None:
        _loop_task.cancel()
    _loop_task = None
    for task in _running.values():
        task.cancel()
    _running.clear()
    _next_run.clear()


def reset_interrupted_runs(db: DBSession) -> None:
    """A run left 'running' by a restart will never finish."""
    for row in db.query(ScheduledTaskRun).filter(ScheduledTaskRun.last_status == "running"):
        row.last_status = "failed"
        row.last_error = "Server restarted while this task was running."
    db.commit()
