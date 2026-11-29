import os
import time

from sqlalchemy import func
from sqlalchemy.orm import Session as DBSession

from app.config import get_settings
from app.models import Derivative, Photo
from app.services import conversion_service, derivative_storage


def _dir_size(path: str) -> int:
    total = 0
    if not os.path.isdir(path):
        return 0
    for dirpath, _dirnames, filenames in os.walk(path):
        for filename in filenames:
            full_path = os.path.join(dirpath, filename)
            if os.path.islink(full_path):
                continue  # symlinks point back into derivatives/ -- don't double-count
            try:
                total += os.path.getsize(full_path)
            except OSError:
                pass
    return total


# A file this new may belong to a conversion that hasn't saved its row yet.
_MIN_ORPHAN_AGE_SECONDS = 3600


def _orphaned_files(db: DBSession) -> list[str]:
    """Files in the derivatives directory that no derivative row points to --
    left behind by an interrupted write, or a copy replaced when its metadata
    was rewritten. Copies of photos whose original is missing are still
    referenced, so they're never orphans: the converted copy is all that's
    left of that photo."""
    settings = get_settings()
    root = settings.derivatives_dir
    if not os.path.isdir(root):
        return []
    referenced = {path for (path,) in db.query(Derivative.storage_path)}
    cutoff = time.time() - _MIN_ORPHAN_AGE_SECONDS
    orphans = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for filename in filenames:
            full_path = os.path.join(dirpath, filename)
            if os.path.relpath(full_path, root) in referenced:
                continue
            try:
                if os.path.getmtime(full_path) > cutoff:
                    continue
            except OSError:
                continue
            orphans.append(full_path)
    return orphans


def get_storage_summary(db: DBSession) -> dict:
    settings = get_settings()
    counts = {
        kind: db.query(Derivative).filter(Derivative.kind == kind).count()
        for kind in ("thumbnail", "preview", "viewable_conversion", "edit_render")
    }
    # From the DB (size_bytes recorded at last scan), not a filesystem walk --
    # library roots can be large, slow, network-mounted archives, and this
    # value is only meant as a rough "how big is my source library" figure.
    library_bytes = (
        db.query(func.coalesce(func.sum(Photo.size_bytes), 0)).filter(~Photo.is_missing).scalar()
    )
    return {
        "library_bytes": library_bytes,
        "derivatives_bytes": _dir_size(settings.derivatives_dir),
        "plex_export_bytes": _dir_size(settings.plex_export_dir),
        "derivative_counts": counts,
        "orphaned_file_count": len(_orphaned_files(db)),
    }


def purge_unused_derivatives(db: DBSession, ctx=None) -> int:
    """Deletes derivative files nothing refers to. Never deletes a derivative
    row, so no photo -- missing original or not -- loses a copy or a version."""
    removed = 0
    for path in _orphaned_files(db):
        try:
            os.remove(path)
        except OSError as exc:
            if ctx is not None:
                ctx.log(f"  [skipped] {path}: {exc}")
            continue
        removed += 1
        if ctx is not None:
            ctx.log(f"Deleted unused file {path}")
    return removed


def regenerate_thumbnails(db: DBSession, ctx=None) -> int:
    for thumbnail in db.query(Derivative).filter(Derivative.kind == "thumbnail").all():
        absolute_path = derivative_storage.derivative_absolute_path(thumbnail.storage_path)
        if os.path.isfile(absolute_path):
            os.remove(absolute_path)
        db.delete(thumbnail)
    db.commit()

    # Every thumbnail is already gone at this point, so one undecodable photo
    # must not abort the rest -- that would leave the whole library blank.
    count = 0
    failed = 0
    photos = db.query(Photo).filter(~Photo.is_missing).all()
    for index, photo in enumerate(photos, start=1):
        try:
            conversion_service.ensure_thumbnail(db, photo)
            count += 1
        except Exception as exc:  # noqa: BLE001 - one bad photo shouldn't fail the whole batch
            db.rollback()
            failed += 1
            if ctx is not None:
                ctx.log(f"  [failed] {photo.relative_path}: {exc}")
        if ctx is not None:
            ctx.set_progress(index, len(photos), photo.relative_path)
    if ctx is not None:
        ctx.log(f"Regenerated {count} thumbnail(s) total, {failed} failed.")
    return count
