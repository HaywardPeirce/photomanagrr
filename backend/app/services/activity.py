import json
from datetime import timedelta
from typing import Any

from sqlalchemy import func, text
from sqlalchemy.orm import Session as DBSession

from app.db.utcnow import utcnow
from app.logging_setup import get_logger
from app.models import Activity, Photo
from app.services.activity_actions import ACTIONS

logger = get_logger(__name__)

# Method names, looked up per call: binding logger.info at import time would
# capture structlog's unconfigured defaults (this module is imported before
# configure_logging runs), bypassing the JSON formatter, redaction and buffer.
_STDOUT_METHODS = {"info": "info", "warn": "warning", "error": "error"}

# logging/ingest-pipelines.md: the level follows the outcome.
_OUTCOME_LEVELS = {
    "failed": "error",
    "partial": "warn",
    "planned": "warn",
    "ok": "info",
    "skipped": "info",
    "recovered": "info",
}

Entity = tuple[str, int] | None


def record_activity(
    db: DBSession,
    action: str,
    message: str,
    *,
    entity: Entity = None,
    data: dict[str, Any] | None = None,
    level: str | None = None,
) -> Activity:
    """The only way to write an activity row. Also writes the matching stdout
    line (every activity entry has one), and commits."""
    info = ACTIONS[action]  # KeyError on purpose: register new actions first
    level = level or info["level"]
    entity_type, entity_id = entity if entity else (None, None)
    row = Activity(
        level=level,
        category=info["category"],
        action=action,
        message=message,
        entity_type=entity_type,
        entity_id=entity_id,
        data=json.dumps(data, default=str) if data else None,
    )
    db.add(row)
    db.commit()
    getattr(logger, _STDOUT_METHODS[level])(
        "activity",
        action=action,
        message=message,
        entityType=entity_type,
        entityId=entity_id,
        **(data or {}),
    )
    return row


def _last_ingest_entry(db: DBSession, photo_id: int, stage: str) -> Activity | None:
    return (
        db.query(Activity)
        .filter(
            Activity.action == "ingest",
            Activity.entity_type == "photo",
            Activity.entity_id == photo_id,
            func.json_extract(Activity.data, "$.stage") == stage,
        )
        .order_by(Activity.id.desc())
        .first()
    )


def record_ingest(
    db: DBSession,
    stage: str,
    outcome: str,
    message: str,
    *,
    run_id: int | None,
    trigger: str,
    photo: Photo | None = None,
    item_id: str | int | None = None,
    data: dict[str, Any] | None = None,
    processing_status: str | None = None,
    error: str | None = None,
) -> Activity | None:
    """One stage of the import pipeline (logging/ingest-pipelines.md).

    - The level follows the outcome.
    - When processing_status is given, the photo's processing state is
      updated in the same commit, so the two can't diverge.
    - A failure identical to the photo's last failure at this stage only goes
      to stdout at debug; success after failures is recorded as 'recovered'
      with the attempt count. Returns None when an entry was deduped."""
    data = dict(data or {})
    if error:
        data["error"] = error
    if photo is not None and processing_status is not None:
        from app.services.conversion_service import set_processing_state

        # A ready photo is past every stage.
        set_processing_state(
            photo,
            processing_status,
            None if processing_status == "ready" else stage,
            error if processing_status == "failed" else None,
        )

    if photo is not None and photo.id is not None and outcome in ("failed", "ok"):
        previous = _last_ingest_entry(db, photo.id, stage)
        previous_data = json.loads(previous.data) if previous and previous.data else {}
        previous_failed = previous_data.get("outcome") == "failed"
        attempts = previous_data.get("attempts", 1) + 1 if previous_failed else 1
        if outcome == "failed" and previous_failed and previous_data.get("error") == error:
            # Same failure again: count the attempt on the existing entry.
            previous_data["attempts"] = attempts
            previous.data = json.dumps(previous_data, default=str)
            db.commit()
            logger.debug("ingest failure repeated", stage=stage, photoId=photo.id, error=error)
            return None
        if outcome == "failed":
            data["attempts"] = attempts
        elif previous_failed:
            outcome = "recovered"
            data["attempts"] = attempts

    data.update(
        stage=stage,
        outcome=outcome,
        runId=run_id,
        itemId=item_id if item_id is not None else (photo.id if photo is not None else None),
        trigger=trigger,
    )
    return record_activity(
        db,
        "ingest",
        message,
        entity=("photo", photo.id) if photo is not None and photo.id is not None else None,
        data=data,
        level=_OUTCOME_LEVELS[outcome],
    )


def prune_activity(db: DBSession, retention_days: int) -> int:
    """Deletes activity older than the retention window, then VACUUMs so the
    database file actually shrinks (logging requirements section 6)."""
    cutoff = utcnow() - timedelta(days=retention_days)
    removed = db.query(Activity).filter(Activity.created_at < cutoff).delete()
    db.commit()
    if removed:
        # VACUUM can't run inside a transaction, so use an autocommit connection.
        with db.get_bind().connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text("VACUUM"))
    return removed
