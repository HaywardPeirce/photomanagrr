from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.utcnow import utcnow


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 'scan' | 'import_convert' | 'convert' | 'edit_render' | 'album_export'
    # | 'thumbnail_regen' | 'purge_derivatives' | 'activity_cleanup'
    type: Mapped[str] = mapped_column(String, nullable=False)
    # 'queued' | 'running' | 'done' | 'partial' | 'failed' | 'interrupted'
    # ('partial': finished, but some items in the batch failed)
    status: Mapped[str] = mapped_column(String, default="queued", nullable=False)
    # 'manual' (a user action) | 'auto' (the scheduler, or chained from
    # another job) -- same code path either way.
    trigger: Mapped[str] = mapped_column(
        String, default="manual", server_default="manual", nullable=False
    )
    target_type: Mapped[str | None] = mapped_column(String, nullable=True)
    target_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    params_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    progress_current: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    progress_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    log_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    error_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # One-line result shown next to the button that started the job
    # ("3 new, 1 updated, 140 unchanged").
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    # What the job is working on right now (e.g. the file being scanned);
    # cleared once it finishes.
    current_item: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_jobs_status", "status"),
        Index("ix_jobs_type_created", "type", "created_at"),
    )
