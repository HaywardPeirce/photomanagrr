import os

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DBSession

from app.config import get_settings
from app.models import AlbumPhoto, Derivative, Photo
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


def _orphaned_derivative_ids(db: DBSession) -> list[int]:
    """Derivatives whose source photo is is_missing (gone after a re-scan)
    and that aren't still referenced by a Plex-visible album export."""
    referenced_ids = {
        row[0]
        for row in db.query(AlbumPhoto.exported_derivative_id).filter(
            AlbumPhoto.exported_derivative_id.isnot(None)
        )
    }
    candidates = (
        db.query(Derivative.id)
        .join(Photo, Photo.id == Derivative.photo_id)
        .filter(Photo.is_missing)
    )
    return [row[0] for row in candidates if row[0] not in referenced_ids]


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
        "orphaned_derivative_count": len(_orphaned_derivative_ids(db)),
    }


def purge_unused_derivatives(db: DBSession, ctx=None) -> int:
    removed = 0
    for derivative_id in _orphaned_derivative_ids(db):
        derivative = db.get(Derivative, derivative_id)
        if derivative is None:
            continue
        absolute_path = derivative_storage.derivative_absolute_path(derivative.storage_path)
        try:
            db.delete(derivative)
            db.commit()
        except IntegrityError:
            # Still referenced as another derivative's parent (edit lineage) --
            # leave it in place rather than breaking that chain.
            db.rollback()
            if ctx is not None:
                ctx.log(
                    f"Skipped derivative {derivative_id} (still referenced by later edit history)."
                )
            continue
        if os.path.isfile(absolute_path):
            os.remove(absolute_path)
        removed += 1
        if ctx is not None:
            ctx.log(f"Purged derivative {derivative_id} ({absolute_path}).")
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
