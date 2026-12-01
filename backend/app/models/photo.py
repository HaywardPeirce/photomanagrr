from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.utcnow import utcnow
from app.models.tag import photo_tags

if TYPE_CHECKING:
    from app.models.tag import Tag


class Photo(Base):
    __tablename__ = "photos"

    id: Mapped[int] = mapped_column(primary_key=True)
    library_root_id: Mapped[int] = mapped_column(ForeignKey("library_roots.id"), nullable=False)
    relative_path: Mapped[str] = mapped_column(String, nullable=False)
    file_hash: Mapped[str] = mapped_column(String, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    # The file's mtime at the last scan. With size_bytes it lets a rescan skip
    # unchanged files without re-reading them to hash (null until rescanned).
    source_mtime: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Where the file was before the scan last saw it move (same content, new
    # path). Lets folder albums follow a renamed or moved folder.
    previous_relative_path: Mapped[str | None] = mapped_column(String, nullable=True)
    format: Mapped[str] = mapped_column(String, nullable=False)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bit_depth: Mapped[int | None] = mapped_column(Integer, nullable=True)
    capture_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # 'exif' | 'manual' | 'file_mtime'
    capture_date_source: Mapped[str] = mapped_column(String, default="exif", nullable=False)
    exif_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    location_city: Mapped[str | None] = mapped_column(String, nullable=True)
    location_country: Mapped[str | None] = mapped_column(String, nullable=True)
    location_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Soft-delete only: a rescan that no longer finds this file flags it here
    # rather than deleting the row, so derivatives/tags/albums referencing it
    # survive a temporarily-unmounted drive or a moved file.
    is_missing: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Where the photo is in import processing, so the UI can show a spinner
    # or error badge instead of a blank tile:
    # 'pending' (scanned, waiting to convert) | 'processing' | 'ready' | 'failed'
    # | 'ignored' (still on disk, but now excluded by the scan's file filter)
    processing_status: Mapped[str] = mapped_column(
        String, default="ready", server_default="ready", nullable=False
    )
    # The ingest stage it's at or failed in (see NOTES.md for the stages).
    processing_stage: Mapped[str | None] = mapped_column(String, nullable=True)
    # Plain-language hint when failed (see app/services/error_hints.py).
    processing_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    processing_updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    tags: Mapped[list["Tag"]] = relationship("Tag", secondary=photo_tags, order_by="Tag.name")
    # No ORM relationship to Person -- PhotoPerson (app/models/photo_person.py)
    # carries extra columns (face region), so it's accessed directly rather
    # than via a secondary= convenience relationship, mirroring AlbumPhoto.

    __table_args__ = (
        UniqueConstraint("library_root_id", "relative_path", name="ix_photos_root_path"),
        Index("ix_photos_hash", "file_hash"),
        Index("ix_photos_capture_date", "capture_date"),
        Index("ix_photos_missing", "is_missing"),
        Index("ix_photos_processing_status", "processing_status"),
    )
