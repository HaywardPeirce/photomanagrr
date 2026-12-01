from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.utcnow import utcnow


class Album(Base):
    __tablename__ = "albums"
    __table_args__ = (Index("ix_albums_parent", "parent_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    # Albums form one tree, which the Plex export mirrors as nested folders.
    # Deleting an album moves its children up to its parent (done in code).
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("albums.id", ondelete="SET NULL"), nullable=True
    )
    # 'tool_only' | 'plex_visible'
    mode: Mapped[str] = mapped_column(String, default="tool_only", nullable=False)
    # The album's folder name in the Plex export, unique among its siblings.
    # Set while the album or anything below it is in Plex (a non-Plex parent
    # still needs a folder to hold its Plex children), otherwise null.
    export_slug: Mapped[str | None] = mapped_column(String, nullable=True)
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
    # 'manual' (added by hand, never removed by a folder sync) | 'folder'
    # (added by a folder sync, removed again when the photo leaves the folder)
    source: Mapped[str] = mapped_column(
        String, default="manual", server_default="manual", nullable=False
    )
    added_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    # Which derivative the symlink currently points at, and its exact on-disk
    # path -- removal/repoint always uses this stored path, never a recomputed guess.
    exported_derivative_id: Mapped[int | None] = mapped_column(
        ForeignKey("derivatives.id"), nullable=True
    )
    exported_symlink_path: Mapped[str | None] = mapped_column(String, nullable=True)
    exported_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (Index("ix_album_photos_photo", "photo_id"),)


class AlbumPhotoExclusion(Base):
    """A photo removed by hand from an album whose folders still contain it,
    so the next folder sync doesn't add it back."""

    __tablename__ = "album_photo_exclusions"

    album_id: Mapped[int] = mapped_column(
        ForeignKey("albums.id", ondelete="CASCADE"), primary_key=True
    )
    photo_id: Mapped[int] = mapped_column(
        ForeignKey("photos.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class FolderAlbumRule(Base):
    """'Make albums from this folder and everything below it.' Synced after
    every scan of its library root."""

    __tablename__ = "folder_album_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    library_root_id: Mapped[int] = mapped_column(
        ForeignKey("library_roots.id", ondelete="CASCADE"), nullable=False
    )
    # Relative to the library root; '' is the root itself.
    folder_path: Mapped[str] = mapped_column(String, nullable=False)
    # Whether albums this rule creates are also Plex albums.
    plex_visible: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class AlbumFolder(Base):
    """Which album a source folder's photos go into. Kept when the album is
    reorganized (moved, combined, flattened) so later scans follow the new
    layout instead of rebuilding the folder tree. album_id is null when the
    folder's album was deleted: the folder is then deliberately left out."""

    __tablename__ = "album_folders"

    id: Mapped[int] = mapped_column(primary_key=True)
    rule_id: Mapped[int] = mapped_column(
        ForeignKey("folder_album_rules.id", ondelete="CASCADE"), nullable=False
    )
    library_root_id: Mapped[int] = mapped_column(ForeignKey("library_roots.id"), nullable=False)
    folder_path: Mapped[str] = mapped_column(String, nullable=False)
    album_id: Mapped[int | None] = mapped_column(
        ForeignKey("albums.id", ondelete="SET NULL"), nullable=True
    )
    # Set when the album was flattened: new subfolders found later join this
    # album instead of becoming sub-albums.
    include_subfolders: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    __table_args__ = (
        UniqueConstraint("library_root_id", "folder_path", name="ix_album_folders_root_path"),
        Index("ix_album_folders_album", "album_id"),
    )
