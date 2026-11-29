from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.utcnow import utcnow


class Album(Base):
    __tablename__ = "albums"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    # 'tool_only' | 'plex_visible'
    mode: Mapped[str] = mapped_column(String, default="tool_only", nullable=False)
    # Assigned once (creation or first toggle to plex_visible) and never changed again --
    # this is what prevents renames from orphaning the on-disk symlink folder.
    export_slug: Mapped[str | None] = mapped_column(String, unique=True, nullable=True)
    cover_photo_id: Mapped[int | None] = mapped_column(ForeignKey("photos.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class AlbumPhoto(Base):
    __tablename__ = "album_photos"

    album_id: Mapped[int] = mapped_column(
        ForeignKey("albums.id", ondelete="CASCADE"), primary_key=True
    )
    photo_id: Mapped[int] = mapped_column(
        ForeignKey("photos.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    added_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    # Which derivative the symlink currently points at, and its exact on-disk
    # path -- removal/repoint always uses this stored path, never a recomputed guess.
    exported_derivative_id: Mapped[int | None] = mapped_column(
        ForeignKey("derivatives.id"), nullable=True
    )
    exported_symlink_path: Mapped[str | None] = mapped_column(String, nullable=True)
    exported_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (Index("ix_album_photos_photo", "photo_id"),)
