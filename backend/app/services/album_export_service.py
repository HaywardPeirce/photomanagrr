import os
import re
import shutil
from collections.abc import Callable

from sqlalchemy.orm import Session as DBSession

from app.config import get_settings
from app.db.utcnow import utcnow
from app.models import Album, AlbumPhoto, Derivative, Photo
from app.services import conversion_service, settings_service

# Characters that can't appear in a folder name on common filesystems.
_UNSAFE_FOLDER_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
_MAX_FOLDER_NAME = 100


def folder_name_for(db: DBSession, name: str, album_id: int | None) -> str:
    """The Plex album folder name: the album's own name (Plex shows folder
    names as album names), made filesystem-safe and unique among albums,
    ignoring case so it also works on case-insensitive filesystems."""
    base = _UNSAFE_FOLDER_CHARS.sub(" ", name)
    base = re.sub(r"\s+", " ", base).strip().strip(".")[:_MAX_FOLDER_NAME].strip() or "Album"
    taken = {
        slug.lower()
        for (slug,) in db.query(Album.export_slug).filter(
            Album.export_slug.isnot(None), Album.id != (album_id or -1)
        )
    }
    candidate, n = base, 2
    while candidate.lower() in taken:
        candidate = f"{base} ({n})"
        n += 1
    return candidate


def _album_export_dir(album: Album) -> str:
    settings = get_settings()
    return os.path.join(settings.plex_export_dir, "albums", album.export_slug)


def _remove_symlink(path: str | None) -> None:
    if path and os.path.lexists(path):
        os.remove(path)


def export_photo_to_album(
    db: DBSession,
    album: Album,
    album_photo: AlbumPhoto,
    photo: Photo,
    job_id: int | None = None,
    trigger: str = "manual",
    log: Callable[[str], None] | None = None,
) -> bool:
    """Ensures `photo` has a current viewable derivative (auto-converting with
    default settings if it doesn't), then (re)creates its relative symlink
    inside the Plex-visible album folder. Relative, not absolute, because our
    app container and the Plex container mount the shared host parent at
    different paths -- only a relative symlink resolves correctly in both.

    A photo whose original is missing keeps its existing copy in the album;
    with no copy at all it's skipped (returns False), since there's nothing
    left to convert. job_id/trigger link any conversion to the export run."""
    current = (
        db.query(Derivative)
        .filter(Derivative.photo_id == photo.id, Derivative.is_current_viewable)
        .first()
    )
    if current is None:
        if photo.is_missing:
            if log:
                log(f"  [skipped] {photo.relative_path}: original missing, no converted copy")
            return False
        if log:
            log(f"Converting {photo.relative_path} (no converted copy yet)")
        app_settings = settings_service.get_app_settings(db)
        current = conversion_service.convert_to_viewable(
            db,
            photo,
            app_settings.default_convert_format,
            app_settings.default_convert_quality,
            job_id,
            trigger,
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
    return True


def unexport_photo_from_album(db: DBSession, album_photo: AlbumPhoto) -> None:
    _remove_symlink(album_photo.exported_symlink_path)
    album_photo.exported_derivative_id = None
    album_photo.exported_symlink_path = None
    album_photo.exported_at = None
    db.commit()


def export_album(
    db: DBSession,
    album: Album,
    job_id: int | None = None,
    trigger: str = "manual",
    log: Callable[[str], None] | None = None,
) -> int:
    """(Re)exports every photo currently in a plex_visible album -- used when
    toggling an album to plex_visible, and safe to re-run to repair symlinks.
    Returns how many photos were exported."""
    exported = 0
    for album_photo in db.query(AlbumPhoto).filter(AlbumPhoto.album_id == album.id).all():
        photo = db.get(Photo, album_photo.photo_id)
        if photo is not None and export_photo_to_album(
            db, album, album_photo, photo, job_id, trigger, log
        ):
            exported += 1
    return exported


def rename_export_folder(db: DBSession, album: Album) -> None:
    """Called after a rename: moves a Plex album's folder to the new name so
    Plex shows it. The symlinks inside are relative to the folder and stay
    at the same depth, so they keep resolving after the move."""
    if album.mode != "plex_visible" or album.export_slug is None:
        return
    new_slug = folder_name_for(db, album.name, album.id)
    if new_slug == album.export_slug:
        return
    old_dir = _album_export_dir(album)
    new_dir = os.path.join(os.path.dirname(old_dir), new_slug)
    if os.path.isdir(old_dir):
        os.rename(old_dir, new_dir)
    album.export_slug = new_slug
    for album_photo in db.query(AlbumPhoto).filter(AlbumPhoto.album_id == album.id):
        if album_photo.exported_symlink_path:
            album_photo.exported_symlink_path = os.path.join(
                new_dir, os.path.basename(album_photo.exported_symlink_path)
            )
    db.commit()


def unexport_album(db: DBSession, album: Album) -> None:
    """Removes the whole on-disk album folder (mode toggle plex_visible -> tool_only)."""
    album_dir = _album_export_dir(album)
    if os.path.isdir(album_dir):
        shutil.rmtree(album_dir)
    for album_photo in db.query(AlbumPhoto).filter(AlbumPhoto.album_id == album.id).all():
        album_photo.exported_derivative_id = None
        album_photo.exported_symlink_path = None
        album_photo.exported_at = None
    # Free the name, unless Plex was turned back on before this ran.
    if album.mode != "plex_visible":
        album.export_slug = None
    db.commit()


def on_derivative_changed(
    db: DBSession, photo_id: int, job_id: int | None = None, trigger: str = "manual"
) -> None:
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
            export_photo_to_album(db, album, album_photo, photo, job_id, trigger)
