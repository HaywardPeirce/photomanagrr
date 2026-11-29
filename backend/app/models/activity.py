from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.utcnow import utcnow


class Activity(Base):
    """The user-facing activity log (ai-project-standards logging section 3):
    meaningful domain events, shown on the Logs page and on each entity's
    timeline. Written only through app.services.activity.record_activity,
    which also writes the matching stdout line."""

    __tablename__ = "activity"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    # 'info' | 'warn' | 'error'
    level: Mapped[str] = mapped_column(String, nullable=False)
    category: Mapped[str] = mapped_column(String, nullable=False)
    # A key from app.services.activity_actions.ACTIONS
    action: Mapped[str] = mapped_column(String, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    # 'photo' | 'album' | 'person' | 'library_root' | 'job' -- or none
    entity_type: Mapped[str | None] = mapped_column(String, nullable=True)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # JSON object; ingest entries carry stage/outcome/runId/itemId/trigger here
    data: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_activity_created", "created_at"),
        Index("ix_activity_action", "action"),
        Index("ix_activity_entity", "entity_type", "entity_id"),
    )
