from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.utcnow import utcnow


class Derivative(Base):
    __tablename__ = "derivatives"

    id: Mapped[int] = mapped_column(primary_key=True)
    photo_id: Mapped[int] = mapped_column(
        ForeignKey("photos.id", ondelete="CASCADE"), nullable=False
    )
    # 'thumbnail' | 'viewable_conversion' | 'edit_render'
    kind: Mapped[str] = mapped_column(String, nullable=False)
    # NULL = derived straight from the original file
    parent_derivative_id: Mapped[int | None] = mapped_column(
        ForeignKey("derivatives.id"), nullable=True
    )
    format: Mapped[str] = mapped_column(String, nullable=False)
    storage_path: Mapped[str] = mapped_column(String, nullable=False)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quality: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Ordered list of edit ops that produced THIS node from its parent (not cumulative)
    ops_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_current_viewable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # For a version decoded straight from the original (no parent): the EXIF
    # orientation its pixels did NOT have applied. Versions made before
    # decoding applied it kept the stored pixels; 1 for everything since.
    # Used to map face boxes onto the version (see photo_frames).
    unapplied_orientation: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )
    created_by_job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    __table_args__ = (
        Index("ix_derivatives_photo", "photo_id", "kind"),
        Index("ix_derivatives_parent", "parent_derivative_id"),
        # Partial unique index: at most one "current" derivative per photo.
        Index(
            "ix_derivatives_current_viewable",
            "photo_id",
            unique=True,
            sqlite_where=text("is_current_viewable = 1"),
        ),
    )
