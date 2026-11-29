from datetime import datetime

from sqlalchemy import DateTime, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.utcnow import utcnow


class AppLog(Base):
    """Raw application-level logs for Settings > App logs -- distinct from the
    per-job status/log_text on Job, which tracks user-triggered operations."""

    __tablename__ = "app_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    level: Mapped[str] = mapped_column(String, nullable=False)
    logger: Mapped[str | None] = mapped_column(String, nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    __table_args__ = (Index("ix_app_logs_level_created", "level", "created_at"),)
