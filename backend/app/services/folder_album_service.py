"""Albums made from library folders.

A FolderAlbumRule says "make albums from this folder and everything below
it". Each source folder maps to one album through an AlbumFolder row, and
that mapping is what later syncs follow: once an album has been moved,
combined or flattened, new photos and new subfolders go where the mapping
now points instead of the folder tree being rebuilt.

A folder album holds the photos directly in its mapped folders. Photos
added by hand stay, and photos removed by hand are remembered
(AlbumPhotoExclusion) so the next sync doesn't add them back.
"""

import os
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import func
from sqlalchemy.orm import Session as DBSession

from app.db.utcnow import utcnow
from app.models import (
    Album,
    AlbumFolder,
    AlbumPhoto,
    AlbumPhotoExclusion,
    FolderAlbumRule,
    LibraryRoot,
    Photo,
)
from app.services import album_export_service, album_tree_service
from app.services.activity import record_activity


@dataclass
class SyncResult:
    folders_followed: int = 0
    albums_created: int = 0
    photos_added: int = 0
    photos_removed: int = 0
    plex_changed: bool = False
    failures: list[dict] = field(default_factory=list)

    def summary(self) -> str:
        parts = [
            f"{count} {label}"
            for count, label in (
                (self.folders_followed, "renamed folder(s) followed"),
                (self.albums_created, "album(s) created"),
                (self.photos_added, "photo(s) added"),
                (self.photos_removed, "photo(s) removed"),
                (len(self.failures), "couldn't be exported to Plex"),
            )
            if count
        ]
        return ", ".join(parts) if parts else "Albums already match the folders"


def normalize_folder_path(path: str) -> str:
    """'' for the library root, otherwise a relative path with no leading,
    trailing or doubled separators. Rejects anything that climbs out."""
    parts = [part for part in path.replace("\\", "/").split("/") if part and part != "."]
    if any(part == ".." for part in parts):
        raise ValueError("Folder path can't contain '..'")
    return os.path.join(*parts) if parts else ""


def is_within(path: str, folder: str) -> bool:
    """Whether `path` is `folder` itself or somewhere below it."""
    return folder == "" or path == folder or path.startswith(folder + os.sep)


def overlapping_rule(
    db: DBSession, library_root_id: int, folder_path: str, exclude_id: int | None = None
) -> FolderAlbumRule | None:
    """A rule on the same folder, one of its parents, or one of its
    subfolders -- two rules can't both own a folder. `exclude_id` skips the
    rule being edited."""
    for rule in db.query(FolderAlbumRule).filter(
        FolderAlbumRule.library_root_id == library_root_id
    ):
        if rule.id == exclude_id:
            continue
        if is_within(folder_path, rule.folder_path) or is_within(rule.folder_path, folder_path):
            return rule
    return None


def list_subfolders(root: LibraryRoot, folder_path: str) -> list[str]:
    """Immediate subfolders of a folder in a library root, for the folder
    picker. Hidden folders are skipped, as the scan skips hidden files."""
    abs_path = os.path.join(root.container_path, folder_path)
    real_root = os.path.realpath(root.container_path)
    if not os.path.realpath(abs_path).startswith(real_root):
        raise ValueError("Folder is outside the library root")
    if not os.path.isdir(abs_path):
        raise FileNotFoundError(folder_path)
    with os.scandir(abs_path) as entries:
        names = [e.name for e in entries if e.is_dir() and not e.name.startswith(".")]
    return sorted(names, key=str.lower)


def _folder_of(relative_path: str) -> str:
    return os.path.dirname(relative_path)


def _photos_by_folder(db: DBSession, library_root_id: int) -> dict[str, list[tuple[int, str]]]:
    """(photo id, relative path) of every photo in a root, grouped by its
    folder. Missing photos are included (they stay in their albums); files
    the scan now ignores aren't."""
    grouped: dict[str, list[tuple[int, str]]] = {}
    rows = db.query(Photo.id, Photo.relative_path).filter(
        Photo.library_root_id == library_root_id, Photo.processing_status != "ignored"
    )
    for photo_id, relative_path in rows:
        grouped.setdefault(_folder_of(relative_path), []).append((photo_id, relative_path))
    return grouped


def _album_name_for(root: LibraryRoot, folder_path: str) -> str:
    return os.path.basename(folder_path) or root.label


def _common_suffix_len(a: list[str], b: list[str]) -> int:
    n = 0
    while n < min(len(a), len(b)) and a[-1 - n] == b[-1 - n]:
        n += 1
    return n


def _follow_renamed_folders(db: DBSession, rule: FolderAlbumRule, root: LibraryRoot) -> int:
    """A folder renamed or moved on disk: the scan already followed its
    photos (by content), so point the folder's mapping -- and those of the
    folders inside it -- at the new path. The albums keep their place in the
    tree, Plex setting and hand edits instead of being emptied and made
    again. An album still named after its old folder takes the new name.

    The new path is worked out from where the folder's photos moved to (the
    scan records each photo's previous path), and only when that's
    unambiguous: one new, unmapped folder. Returns how many folders were
    followed."""
    mappings = {
        m.folder_path: m
        for m in db.query(AlbumFolder).filter(AlbumFolder.library_root_id == root.id)
    }

    def gone(path: str) -> bool:
        return not os.path.isdir(os.path.join(root.container_path, path))

    followed = 0
    vanished = [m for m in mappings.values() if m.rule_id == rule.id and gone(m.folder_path)]
    # Deepest first: a leaf folder with photos tells where its parents went.
    for mapping in sorted(vanished, key=lambda m: -m.folder_path.count(os.sep)):
        if mappings.get(mapping.folder_path) is not mapping:
            continue  # already followed as part of a parent
        # Where the photos the scan saw leave this folder went.
        new_folders = {
            _folder_of(relative_path)
            for relative_path, previous in db.query(
                Photo.relative_path, Photo.previous_relative_path
            ).filter(Photo.library_root_id == root.id, Photo.previous_relative_path.isnot(None))
            if _folder_of(previous) == mapping.folder_path
        } - set(mappings)
        new_folders = {f for f in new_folders if not gone(f)}
        if len(new_folders) != 1:
            continue
        old_parts = mapping.folder_path.split(os.sep) if mapping.folder_path else []
        new_parts = new_folders.pop().split(os.sep)
        # 'Slides/1974/Roll 1' -> 'Slides/1974 Summer/Roll 1' means the
        # folder 'Slides/1974' became 'Slides/1974 Summer'. Take the longest
        # shared ending whose old parent folder is really gone ('Slides/1974'
        # -> 'Slides/Archive/1974' shares '1974', but 'Slides' still exists).
        old_prefix = new_prefix = None
        for keep in range(_common_suffix_len(old_parts, new_parts), -1, -1):
            candidate = os.path.join(*old_parts[: len(old_parts) - keep] or [""])
            if candidate and gone(candidate):
                old_prefix = candidate
                new_prefix = os.path.join(*new_parts[: len(new_parts) - keep] or [""])
                break
        if old_prefix is None or not new_prefix:
            continue
        for old_path, moved in sorted(mappings.items()):
            if not is_within(old_path, old_prefix) or not gone(old_path):
                continue
            new_path = new_prefix + old_path[len(old_prefix) :]
            if new_path in mappings:
                continue
            album = db.get(Album, moved.album_id) if moved.album_id is not None else None
            if album is not None and album.name == _album_name_for(root, old_path):
                album.name = _album_name_for(root, new_path)
                album_export_service.rename_export_folder(db, album)
            moved.folder_path = new_path
            del mappings[old_path]
            mappings[new_path] = moved
            followed += 1
        if is_within(rule.folder_path, old_prefix):
            rule.folder_path = new_prefix + rule.folder_path[len(old_prefix) :]
        db.commit()
    return followed


def _map_new_folders(
    db: DBSession,
    rule: FolderAlbumRule,
    root: LibraryRoot,
    folders_with_photos: set[str],
    adopted: list[Album],
) -> list[Album]:
    """Gives every folder under the rule that has photos (or has subfolders
    with photos) a mapping, creating albums for the new ones. Returns the
    albums created; albums moved inside a new one are added to `adopted`."""
    needed: set[str] = set()
    for folder in folders_with_photos:
        if not is_within(folder, rule.folder_path):
            continue
        while True:
            needed.add(folder)
            if folder == rule.folder_path:
                break
            folder = os.path.dirname(folder)

    mappings = {
        m.folder_path: m
        for m in db.query(AlbumFolder).filter(AlbumFolder.library_root_id == root.id)
    }
    created: list[Album] = []
    # Parents first, so each new folder can see where its parent went.
    for folder in sorted(needed, key=lambda f: (f.count(os.sep) if f else -1, f.lower())):
        if folder in mappings:
            continue
        nearest = None
        if folder != rule.folder_path:
            parent = os.path.dirname(folder)
            while nearest is None:
                nearest = mappings.get(parent)
                if parent == rule.folder_path:
                    break
                parent = os.path.dirname(parent)

        if nearest is not None and nearest.include_subfolders:
            # Below a flattened album: join it (or stay out, if it was deleted).
            mapping = AlbumFolder(
                rule_id=rule.id,
                library_root_id=root.id,
                folder_path=folder,
                album_id=nearest.album_id,
                include_subfolders=True,
            )
        else:
            parent_album_id = _nearest_album_id(mappings, folder, rule.folder_path)
            album = Album(
                name=_album_name_for(root, folder),
                parent_id=parent_album_id,
                mode="plex_visible" if rule.plex_visible else "tool_only",
            )
            db.add(album)
            db.flush()
            created.append(album)
            mapping = AlbumFolder(
                rule_id=rule.id,
                library_root_id=root.id,
                folder_path=folder,
                album_id=album.id,
            )
            # A source widened to a parent folder: the albums that were at
            # the top for its subfolders go inside the new album. Albums
            # someone has already put elsewhere are left where they are.
            for child_path, child_mapping in mappings.items():
                if child_mapping.album_id is None or os.path.dirname(child_path) != folder:
                    continue
                child = db.get(Album, child_mapping.album_id)
                if child is not None and child.parent_id is None and child.id != album.id:
                    child.parent_id = album.id
                    album_tree_service.reslug(db, child)
                    adopted.append(child)
        db.add(mapping)
        db.flush()
        mappings[folder] = mapping
    return created


def _nearest_album_id(
    mappings: dict[str, AlbumFolder], folder: str, rule_folder: str
) -> int | None:
    """The album of the closest parent folder that still has one -- a folder
    whose album was deleted passes its subfolders up a level, the same way
    deleting an album moves its sub-albums up."""
    if folder == rule_folder:
        return None
    parent = os.path.dirname(folder)
    while True:
        mapping = mappings.get(parent)
        if mapping is not None and mapping.album_id is not None:
            return mapping.album_id
        if parent == rule_folder:
            return None
        parent = os.path.dirname(parent)


def _reconcile_album(
    db: DBSession,
    album: Album,
    desired: list[tuple[int, str]],
    result: SyncResult,
    job_id: int | None,
    trigger: str,
    log: Callable[[str], None] | None,
) -> None:
    """Adds the folder photos the album is missing (in filename order) and
    removes folder-added photos no longer in its folders. Photos added by
    hand are never removed here."""
    excluded = {
        photo_id
        for (photo_id,) in db.query(AlbumPhotoExclusion.photo_id).filter(
            AlbumPhotoExclusion.album_id == album.id
        )
    }
    desired_ids = {photo_id for photo_id, _ in desired} - excluded
    current = {
        ap.photo_id: ap for ap in db.query(AlbumPhoto).filter(AlbumPhoto.album_id == album.id)
    }

    removed = [
        ap for ap in current.values() if ap.source == "folder" and ap.photo_id not in desired_ids
    ]
    for album_photo in removed:
        if album_photo.exported_symlink_path:
            album_export_service.unexport_photo_from_album(db, album_photo)
            result.plex_changed = True
        db.delete(album_photo)
    result.photos_removed += len(removed)

    next_position = (
        db.query(func.max(AlbumPhoto.position)).filter(AlbumPhoto.album_id == album.id).scalar()
        or 0
    )
    added: list[AlbumPhoto] = []
    for photo_id, _path in sorted(desired, key=lambda item: item[1].lower()):
        if photo_id not in desired_ids or photo_id in current:
            continue
        next_position += 1
        album_photo = AlbumPhoto(
            album_id=album.id, photo_id=photo_id, position=next_position, source="folder"
        )
        db.add(album_photo)
        added.append(album_photo)
        current[photo_id] = album_photo
    db.commit()
    result.photos_added += len(added)

    if album.mode != "plex_visible" or not added:
        return
    result.plex_changed = True
    for album_photo in added:
        photo = db.get(Photo, album_photo.photo_id)
        if photo is None:
            continue
        try:
            album_export_service.export_photo_to_album(
                db, album, album_photo, photo, job_id, trigger, log
            )
        except Exception as exc:  # noqa: BLE001 - one bad photo shouldn't stop the sync
            db.rollback()
            if log:
                log(f"  [failed] {photo.relative_path}: {exc}")
            result.failures.append({"photoId": photo.id, "path": photo.relative_path})


def sync(
    db: DBSession,
    rules: list[FolderAlbumRule],
    job_id: int | None = None,
    trigger: str = "manual",
    log: Callable[[str], None] | None = None,
) -> SyncResult:
    """Creates albums for new folders under `rules`, then brings every
    folder album's photos in line with its folders."""
    result = SyncResult()
    photos_cache: dict[int, dict[str, list[tuple[int, str]]]] = {}

    def photos_in(root_id: int) -> dict[str, list[tuple[int, str]]]:
        if root_id not in photos_cache:
            photos_cache[root_id] = _photos_by_folder(db, root_id)
        return photos_cache[root_id]

    for rule in rules:
        root = db.get(LibraryRoot, rule.library_root_id)
        if root is None:
            continue
        result.folders_followed += _follow_renamed_folders(db, rule, root)
        adopted: list[Album] = []
        created = _map_new_folders(db, rule, root, set(photos_in(root.id)), adopted)
        db.commit()
        for album in adopted:
            if log:
                log(f"Moved '{album.name}' inside its parent folder's new album")
            count, failures = album_export_service.rebuild_export(db, album, job_id, trigger, log)
            result.plex_changed = result.plex_changed or count > 0
            result.failures.extend(failures)
        for album in created:
            folder = (
                db.query(AlbumFolder.folder_path).filter(AlbumFolder.album_id == album.id).scalar()
            )
            if log:
                log(f"Created album '{album.name}' from {os.path.join(root.label, folder)}")
            record_activity(
                db,
                "album_created",
                f'Created album "{album.name}" from the folder {os.path.join(root.label, folder)}'
                + (" (also a Plex album)" if album.mode == "plex_visible" else ""),
                entity=("album", album.id),
                data={
                    "mode": album.mode,
                    "source": "folder",
                    "ruleId": rule.id,
                    "libraryRootId": root.id,
                    "folder": folder,
                    "runId": job_id,
                },
            )
        result.albums_created += len(created)
        rule.last_synced_at = utcnow()
        db.commit()

    # Every folder album, not just this rule's: a combined album can hold
    # folders from more than one rule.
    desired_by_album: dict[int, list[tuple[int, str]]] = {}
    for mapping in db.query(AlbumFolder).filter(AlbumFolder.album_id.isnot(None)):
        photos = photos_in(mapping.library_root_id).get(mapping.folder_path, [])
        desired_by_album.setdefault(mapping.album_id, []).extend(photos)
    for album_id, desired in desired_by_album.items():
        album = db.get(Album, album_id)
        if album is not None:
            _reconcile_album(db, album, desired, result, job_id, trigger, log)
    return result


def rules_for_root(db: DBSession, library_root_id: int) -> list[FolderAlbumRule]:
    return (
        db.query(FolderAlbumRule)
        .filter(FolderAlbumRule.library_root_id == library_root_id)
        .order_by(FolderAlbumRule.id)
        .all()
    )


def _detach_mappings(db: DBSession, library_root_id: int, mappings: list[AlbumFolder]) -> None:
    """Stops syncing these folders: their albums stay as ordinary albums,
    and the photos the folders added become hand-added so nothing
    disappears. Deletes the mappings."""
    folders_by_album: dict[int, set[str]] = {}
    for mapping in mappings:
        if mapping.album_id is not None:
            folders_by_album.setdefault(mapping.album_id, set()).add(mapping.folder_path)
    for album_id, folders in folders_by_album.items():
        rows = (
            db.query(AlbumPhoto, Photo.relative_path, Photo.library_root_id)
            .join(Photo, Photo.id == AlbumPhoto.photo_id)
            .filter(AlbumPhoto.album_id == album_id, AlbumPhoto.source == "folder")
        )
        for album_photo, relative_path, root_id in rows:
            if root_id == library_root_id and _folder_of(relative_path) in folders:
                album_photo.source = "manual"
    for mapping in mappings:
        db.delete(mapping)
    db.commit()


def detach_rule(db: DBSession, rule: FolderAlbumRule) -> None:
    """Before a rule is deleted: its albums stay as ordinary albums."""
    mappings = db.query(AlbumFolder).filter(AlbumFolder.rule_id == rule.id).all()
    _detach_mappings(db, rule.library_root_id, mappings)


def change_rule_folder(db: DBSession, rule: FolderAlbumRule, folder_path: str) -> int:
    """Points a rule at a different folder in the same root. Folders now
    outside it stop syncing (their albums stay, as ordinary albums); the
    next sync makes albums for folders newly inside it. Returns how many
    folders were let go."""
    outside = [
        m
        for m in db.query(AlbumFolder).filter(AlbumFolder.rule_id == rule.id)
        if not is_within(m.folder_path, folder_path)
    ]
    _detach_mappings(db, rule.library_root_id, outside)
    rule.folder_path = folder_path
    db.commit()
    return len(outside)


def remember_removals(db: DBSession, album_id: int, photo_ids: list[int]) -> None:
    """Hand-removing photos from a folder album: remember it so the next
    sync leaves them out."""
    if not db.query(AlbumFolder).filter(AlbumFolder.album_id == album_id).first():
        return
    for photo_id in photo_ids:
        if db.get(AlbumPhotoExclusion, (album_id, photo_id)) is None:
            db.add(AlbumPhotoExclusion(album_id=album_id, photo_id=photo_id))
    db.commit()


def forget_removals(db: DBSession, album_id: int, photo_ids: list[int] | None = None) -> int:
    """Hand-adding a photo back (or "Restore removed photos"). Returns how
    many were forgotten."""
    query = db.query(AlbumPhotoExclusion).filter(AlbumPhotoExclusion.album_id == album_id)
    if photo_ids is not None:
        query = query.filter(AlbumPhotoExclusion.photo_id.in_(photo_ids))
    count = query.delete(synchronize_session=False)
    db.commit()
    return count
