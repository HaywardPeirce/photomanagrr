import json

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session as DBSession

from app.db.session import get_db
from app.models import Activity
from app.services.activity_actions import ACTIONS, INGEST_OUTCOMES, INGEST_STAGES, LEVELS

router = APIRouter(prefix="/activity", tags=["activity"])

# Bulk actions carry the ids they touched in data, so an entity's timeline
# also shows e.g. a bulk tag that included this photo.
_RELATED_ID_KEYS = {
    "photo": ("photoId", "photoIds"),
    "person": ("personId", "personIds"),
    "album": ("albumId", "albumIds"),
}
_LEVEL_RANK = {level: rank for rank, level in enumerate(LEVELS)}


def _related_to(entity_type: str, entity_id: int):
    clauses = [(Activity.entity_type == entity_type) & (Activity.entity_id == entity_id)]
    single, many = _RELATED_ID_KEYS.get(entity_type, (None, None))
    if single:
        clauses.append(func.json_extract(Activity.data, f"$.{single}") == entity_id)
    if many:
        clauses.append(
            text(
                f"EXISTS (SELECT 1 FROM json_each(activity.data, '$.{many}')"
                " WHERE json_each.value = :related_id)"
            ).bindparams(related_id=entity_id)
        )
    return or_(*clauses)


def _out(row: Activity) -> dict:
    return {
        "id": row.id,
        "created_at": row.created_at,
        "level": row.level,
        "category": row.category,
        "action": row.action,
        "message": row.message,
        "entity_type": row.entity_type,
        "entity_id": row.entity_id,
        "data": json.loads(row.data) if row.data else None,
    }


@router.get("")
def list_activity(
    level: str | None = None,
    category: str | None = None,
    action: str | None = None,
    stage: str | None = None,
    outcome: str | None = None,
    q: str | None = None,
    run_id: int | None = None,
    entity_type: str | None = None,
    entity_id: int | None = None,
    before_id: int | None = None,
    limit: int = Query(100, ge=1, le=500),
    db: DBSession = Depends(get_db),
) -> dict:
    """Newest first. `level` is a minimum (warn also returns error); unknown
    filter values are ignored. Page with before_id = the previous next_before_id."""
    query = db.query(Activity)
    if level in _LEVEL_RANK:
        query = query.filter(Activity.level.in_(LEVELS[_LEVEL_RANK[level] :]))
    if category:
        query = query.filter(Activity.category == category)
    if action in ACTIONS:
        query = query.filter(Activity.action == action)
    if stage in INGEST_STAGES:
        query = query.filter(func.json_extract(Activity.data, "$.stage") == stage)
    if outcome in INGEST_OUTCOMES:
        query = query.filter(func.json_extract(Activity.data, "$.outcome") == outcome)
    if q:
        query = query.filter(Activity.message.ilike(f"%{q}%"))
    if run_id is not None:
        query = query.filter(func.json_extract(Activity.data, "$.runId") == run_id)
    if entity_type and entity_id is not None:
        query = query.filter(_related_to(entity_type, entity_id))
    if before_id is not None:
        query = query.filter(Activity.id < before_id)
    rows = query.order_by(Activity.id.desc()).limit(limit + 1).all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    return {
        "items": [_out(row) for row in rows],
        "next_before_id": rows[-1].id if has_more else None,
    }


@router.get("/actions")
def list_actions() -> dict:
    """The shared action registry, so the UI's labels and filters match
    exactly what the server writes."""
    return {
        "actions": ACTIONS,
        "categories": sorted({info["category"] for info in ACTIONS.values()}),
        "levels": list(LEVELS),
        "stages": list(INGEST_STAGES),
        "outcomes": list(INGEST_OUTCOMES),
    }
