from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session as DBSession

from app.db.session import get_db
from app.log_buffer import BUFFER_SIZE, buffer_handler
from app.models import LibraryRoot, Photo, ScheduledTaskRun
from app.services import scheduler
from app.services.photo_presentation import attach_derivative_ids

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/logs")
def recent_logs(
    level: str | None = None,
    module: str | None = None,
    limit: int = Query(500, ge=1, le=BUFFER_SIZE),
) -> list[dict]:
    """The most recent stdout log entries, newest first. Read-only, so a
    deployed instance can be inspected without shell access to the container.
    `level` is a minimum severity (e.g. warn returns warning, error, fatal)."""
    return buffer_handler.entries(level=level, module=module, limit=limit)


def _task_out(db: DBSession, task: scheduler.ScheduledTask) -> dict:
    run = db.get(ScheduledTaskRun, task.key)
    enabled = task.is_enabled(db)
    return {
        "key": task.key,
        "label": task.label,
        "description": task.description,
        "schedule": task.schedule,
        "enabled": enabled,
        "running": scheduler.is_running(task.key),
        "next_run_at": scheduler.next_run_utc(task.key) if enabled else None,
        "next_run_local": scheduler.next_run_local(task.key) if enabled else None,
        "last_run_at": run.last_run_at if run else None,
        "last_status": run.last_status if run else None,
        "last_error": run.last_error if run else None,
        "last_duration_ms": run.last_duration_ms if run else None,
        "last_job_ids": [int(i) for i in run.last_job_ids.split(",")]
        if run and run.last_job_ids
        else [],
    }


@router.get("/scheduled-tasks")
def list_scheduled_tasks(db: DBSession = Depends(get_db)) -> list[dict]:
    return [_task_out(db, task) for task in scheduler.TASKS]


@router.post("/scheduled-tasks/{key}/run", status_code=202)
async def run_scheduled_task(key: str, db: DBSession = Depends(get_db)) -> dict:
    task = scheduler.TASKS_BY_KEY.get(key)
    if task is None:
        raise HTTPException(status_code=404, detail="Scheduled task not found")
    scheduler.trigger_now(key)
    return _task_out(db, task)


@router.get("/needs-attention")
def needs_attention(db: DBSession = Depends(get_db)) -> list[dict]:
    """Photos stuck in the import pipeline: failed at some stage, each with
    its plain-language hint. Retry is a normal convert."""
    photos = (
        db.query(Photo)
        .filter(Photo.processing_status == "failed", ~Photo.is_missing)
        .order_by(Photo.processing_updated_at.desc())
        .all()
    )
    attach_derivative_ids(db, photos)
    labels = dict(db.query(LibraryRoot.id, LibraryRoot.label).all())
    return [
        {
            "photo_id": p.id,
            "relative_path": p.relative_path,
            "library_root": labels.get(p.library_root_id),
            "stage": p.processing_stage,
            "error": p.processing_error,
            "updated_at": p.processing_updated_at,
            "thumbnail_derivative_id": getattr(p, "thumbnail_derivative_id", None),
        }
        for p in photos
    ]
