import os
import re
from collections.abc import Callable

from sqlalchemy.orm import Session as DBSession

from app.config import get_settings
from app.db.utcnow import utcnow
from app.models import Album, AlbumPhoto, Derivative, Photo
from app.services import conversion_service, settings_service

# Characters that can't appear in a folder name on common filesystems.
_UNSAFE_FOLDER_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
_MAX_FOLDER_NAME = 100


def folder_name_for(
    db: DBSession, name: str, album_id: int | None, parent_id: int | None = None
) -> str:
    """The Plex album folder name: the album's own name (Plex shows folder
    names as album names), made filesystem-safe and unique among its sibling
    albums, ignoring case so it also works on case-insensitive filesystems."""
    base = _UNSAFE_FOLDER_CHARS.sub(" ", name)
    base = re.sub(r"\s+", " ", base).strip().strip(".")[:_MAX_FOLDER_NAME].strip() or "Album"
    siblings = db.query(Album.export_slug).filter(
        Album.export_slug.isnot(None), Album.id != (album_id or -1)
    )
    siblings = siblings.filter(
        Album.parent_id.is_(None) if parent_id is None else Album.parent_id == parent_id
    )
    taken = {slug.lower() for (slug,) in siblings}
    candidate, n = base, 2
    while candidate.lower() in taken:
        candidate = f"{base} ({n})"
        n += 1
    return candidate


def _albums_dir() -> str:
    return os.path.join(get_settings().plex_export_dir, "albums")


def ancestors(db: DBSession, album: Album) -> list[Album]:
    """Parent first, then up to the top level."""
    chain: list[Album] = []
    seen = {album.id}
    parent_id = album.parent_id
    while parent_id is not None and parent_id not in seen:
        parent = db.get(Album, parent_id)
        if parent is None:
            break
        chain.append(parent)
        seen.add(parent.id)
        parent_id = parent.parent_id
    return chain


def descendants(db: DBSession, album: Album) -> list[Album]:
    """Every album below this one, breadth-first."""
    found: list[Album] = []
    frontier = [album.id]
    seen = {album.id}
    while frontier:
        children = db.query(Album).filter(Album.parent_id.in_(frontier)).order_by(Album.id).all()
        children = [child for child in children if child.id not in seen]
        found.extend(children)
        seen.update(child.id for child in children)
        frontier = [child.id for child in children]
    return found


def _album_export_dir(db: DBSession, album: Album) -> str:
    """Nested to mirror the album tree: albums/<top>/<...>/<album>."""
    chain = [album, *ancestors(db, album)]
    return os.path.join(_albums_dir(), *(a.export_slug or "" for a in reversed(chain)))


def needs_export_folder(db: DBSession, album: Album) -> bool:
    """A Plex album needs a folder, and so does any album with a Plex album
    somewhere below it (to hold that album's folder)."""
    return album.mode == "plex_visible" or any(
        child.mode == "plex_visible" for child in descendants(db, album)
    )


def ensure_export_slugs(db: DBSession, album: Album) -> None:
    """Gives the album and everything above it a folder name, top-down so
    each name is unique among its siblings. Call before exporting."""
    for item in reversed([album, *ancestors(db, album)]):
        if item.export_slug is None:
            item.export_slug = folder_name_for(db, item.name, item.id, item.parent_id)
            db.flush()


def release_export_slugs(db: DBSession, album: Album | None) -> None:
    """Frees the folder names of the album and its ancestors once nothing
    at or below them is in Plex any more."""
    if album is None:
        return
    for item in [album, *ancestors(db, album)]:
        if item.export_slug is not None and not needs_export_folder(db, item):
            item.export_slug = None
    db.flush()


def prune_empty_folders() -> None:
    """Removes folders left empty under the Plex albums folder after albums
    were moved, merged or taken out of Plex. Only empty folders are removed,
    so nothing still in use can be touched."""
    albums_dir = _albums_dir()
    if not os.path.isdir(albums_dir):
        return
    for dirpath, _dirnames, _filenames in os.walk(albums_dir, topdown=False):
        if dirpath != albums_dir and not os.listdir(dirpath):
            os.rmdir(dirpath)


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
    ensure_export_slugs(db, album)
    album_dir = _album_export_dir(db, album)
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
    """Called after a rename: moves the album's folder to the new name so
    Plex shows it. Everything below moves with it, and the symlinks stay at
    the same depth, so their relative targets keep resolving."""
    if album.export_slug is None:
        return
    new_slug = folder_name_for(db, album.name, album.id, album.parent_id)
    if new_slug == album.export_slug:
        return
    old_dir = _album_export_dir(db, album)
    album.export_slug = new_slug
    new_dir = _album_export_dir(db, album)
    if os.path.isdir(old_dir):
        os.rename(old_dir, new_dir)
    subtree_ids = [album.id, *(a.id for a in descendants(db, album))]
    for album_photo in db.query(AlbumPhoto).filter(AlbumPhoto.album_id.in_(subtree_ids)):
        path = album_photo.exported_symlink_path
        if path and (path == old_dir or path.startswith(old_dir + os.sep)):
            album_photo.exported_symlink_path = new_dir + path[len(old_dir) :]
    db.commit()


def rebuild_export(
    db: DBSession,
    album: Album,
    job_id: int | None = None,
    trigger: str = "manual",
    log: Callable[[str], None] | None = None,
) -> tuple[int, list[dict]]:
    """Re-exports every Plex album at or below `album` into its current
    place in the tree -- after a move, merge or flatten changed where their
    folders belong. Each symlink is rewritten from its stored path, then
    empty leftover folders are removed. Returns (exported, failures)."""
    exported = 0
    failures: list[dict] = []
    for item in [album, *descendants(db, album)]:
        if item.mode != "plex_visible":
            continue
        for album_photo in db.query(AlbumPhoto).filter(AlbumPhoto.album_id == item.id).all():
            photo = db.get(Photo, album_photo.photo_id)
            if photo is None:
                continue
            try:
                if export_photo_to_album(db, item, album_photo, photo, job_id, trigger, log):
                    exported += 1
            except Exception as exc:  # noqa: BLE001 - one bad photo shouldn't stop the rest
                db.rollback()
                if log:
                    log(f"  [failed] {photo.relative_path}: {exc}")
                failures.append({"photoId": photo.id, "path": photo.relative_path})
    prune_empty_folders()
    return exported, failures


def unexport_album(db: DBSession, album: Album) -> None:
    """Removes the album's own photo links from Plex (mode toggle
    plex_visible -> tool_only, or deletion). Folders of Plex albums below it
    are left alone; its folder goes once it's empty."""
    for album_photo in db.query(AlbumPhoto).filter(AlbumPhoto.album_id == album.id).all():
        _remove_symlink(album_photo.exported_symlink_path)
        album_photo.exported_derivative_id = None
        album_photo.exported_symlink_path = None
        album_photo.exported_at = None
    # Free the name, unless Plex was turned back on before this ran.
    release_export_slugs(db, album)
    db.commit()
    prune_empty_folders()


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
