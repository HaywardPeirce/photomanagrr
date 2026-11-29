import os
import re
import secrets
import shutil

from sqlalchemy.orm import Session as DBSession

from app.config import get_settings
from app.db.utcnow import utcnow
from app.models import Album, AlbumPhoto, Derivative, Photo
from app.services import conversion_service, settings_service


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "album"


def generate_export_slug(name: str) -> str:
    """Assigned once (album creation, or first toggle to plex_visible) and
    never regenerated -- this is the anti-orphan mechanism: renaming an album
    only changes the DB `name`, the on-disk folder name never moves, so a
    rename can never orphan symlinks."""
    return f"{_slugify(name)}-{secrets.token_hex(3)}"


def _album_export_dir(album: Album) -> str:
    settings = get_settings()
    return os.path.join(settings.plex_export_dir, "albums", album.export_slug)


def _remove_symlink(path: str | None) -> None:
    if path and os.path.lexists(path):
        os.remove(path)


def export_photo_to_album(
    db: DBSession, album: Album, album_photo: AlbumPhoto, photo: Photo
) -> None:
    """Ensures `photo` has a current viewable derivative (auto-converting with
    default settings if it doesn't), then (re)creates its relative symlink
    inside the Plex-visible album folder. Relative, not absolute, because our
    app container and the Plex container mount the shared host parent at
    different paths -- only a relative symlink resolves correctly in both."""
    current = (
        db.query(Derivative)
        .filter(Derivative.photo_id == photo.id, Derivative.is_current_viewable)
        .first()
    )
    if current is None:
        app_settings = settings_service.get_app_settings(db)
        current = conversion_service.convert_to_viewable(
            db, photo, app_settings.default_convert_format, app_settings.default_convert_quality
        )

    settings = get_settings()
    album_dir = _album_export_dir(album)
    os.makedirs(album_dir, exist_ok=True)

    ext = "jpg" if current.format == "JPEG" else current.format.lower()
    filename = f"{album_photo.position:04d}-{photo.id}.{ext}"
    symlink_path = os.path.join(album_dir, filename)

    # A previous symlink for this photo may point at a stale derivative or
    # have a different filename (position/extension changed) -- drop it
    # before writing the new one, using the stored path, never a guess.
    _remove_symlink(album_photo.exported_symlink_path)
    if os.path.lexists(symlink_path):
        os.remove(symlink_path)

    target_absolute = os.path.join(settings.derivatives_dir, current.storage_path)
    relative_target = os.path.relpath(target_absolute, start=os.path.dirname(symlink_path))
    os.symlink(relative_target, symlink_path)

    album_photo.exported_derivative_id = current.id
    album_photo.exported_symlink_path = symlink_path
    album_photo.exported_at = utcnow()
    db.commit()


def unexport_photo_from_album(db: DBSession, album_photo: AlbumPhoto) -> None:
    _remove_symlink(album_photo.exported_symlink_path)
    album_photo.exported_derivative_id = None
    album_photo.exported_symlink_path = None
    album_photo.exported_at = None
    db.commit()


def export_album(db: DBSession, album: Album) -> None:
    """(Re)exports every photo currently in a plex_visible album -- used when
    toggling an album to plex_visible, and safe to re-run to repair symlinks."""
    for album_photo in db.query(AlbumPhoto).filter(AlbumPhoto.album_id == album.id).all():
        photo = db.get(Photo, album_photo.photo_id)
        if photo is not None:
            export_photo_to_album(db, album, album_photo, photo)


def unexport_album(db: DBSession, album: Album) -> None:
    """Removes the whole on-disk album folder (mode toggle plex_visible -> tool_only)."""
    album_dir = _album_export_dir(album)
    if os.path.isdir(album_dir):
        shutil.rmtree(album_dir)
    for album_photo in db.query(AlbumPhoto).filter(AlbumPhoto.album_id == album.id).all():
        album_photo.exported_derivative_id = None
        album_photo.exported_symlink_path = None
        album_photo.exported_at = None
    db.commit()


def on_derivative_changed(db: DBSession, photo_id: int) -> None:
    """Called after a photo's current derivative changes (re-conversion or a
    future edit) so any Plex-visible albums referencing it get their symlink
    repointed automatically -- editing integrates with albums without a
    manual re-export step."""
    album_photos = (
        db.query(AlbumPhoto)
        .join(Album, Album.id == AlbumPhoto.album_id)
        .filter(AlbumPhoto.photo_id == photo_id, Album.mode == "plex_visible")
        .all()
    )
    for album_photo in album_photos:
        album = db.get(Album, album_photo.album_id)
        photo = db.get(Photo, photo_id)
        if album is not None and photo is not None:
            export_photo_to_album(db, album, album_photo, photo)
