from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.utcnow import utcnow


class AppSettings(Base):
    """Singleton row (id is always 1) holding Plex integration, conversion
    defaults and background-task settings."""

    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    plex_base_url: Mapped[str | None] = mapped_column(String, nullable=True)
    plex_token: Mapped[str | None] = mapped_column(String, nullable=True)
    plex_section_id: Mapped[str | None] = mapped_column(String, nullable=True)
    plex_auto_refresh: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # 'JPEG' | 'AVIF'
    default_convert_format: Mapped[str] = mapped_column(String, default="JPEG", nullable=False)
    default_convert_quality: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    # Activity rows older than this are pruned by the daily cleanup task.
    activity_retention_days: Mapped[int] = mapped_column(
        Integer, default=90, server_default="90", nullable=False
    )
    # Rescan every enabled library root each night (off by default).
    nightly_rescan_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    __table_args__ = (CheckConstraint("id = 1", name="ck_app_settings_singleton"),)
