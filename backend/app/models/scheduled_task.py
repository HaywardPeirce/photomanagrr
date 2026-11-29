from datetime import datetime

from sqlalchemy import DateTime, Float, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ScheduledTaskRun(Base):
    """Last-run status per scheduled task (logging section 4). The tasks
    themselves are defined in code (app/services/scheduler.py); this only
    remembers how each one last went, so it survives restarts."""

    __tablename__ = "scheduled_tasks"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # 'running' | 'done' | 'partial' | 'failed'
    last_status: Mapped[str | None] = mapped_column(String, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Comma-separated ids of the jobs the last run queued
    last_job_ids: Mapped[str | None] = mapped_column(String, nullable=True)
