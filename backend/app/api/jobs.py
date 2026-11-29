from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session as DBSession

from app.db.session import get_db
from app.models import Job
from app.schemas.job import JobOut

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=list[JobOut])
def list_jobs(
    status: str | None = Query(None, description="One status, or several comma-separated"),
    job_type: str | None = None,
    target_type: str | None = None,
    target_id: int | None = None,
    limit: int = Query(100, ge=1, le=500),
    db: DBSession = Depends(get_db),
) -> list[Job]:
    query = db.query(Job)
    if status:
        query = query.filter(Job.status.in_(status.split(",")))
    if job_type:
        query = query.filter(Job.type == job_type)
    if target_type:
        query = query.filter(Job.target_type == target_type)
    if target_id is not None:
        query = query.filter(Job.target_id == target_id)
    return query.order_by(Job.created_at.desc(), Job.id.desc()).limit(limit).all()


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: DBSession = Depends(get_db)) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job
