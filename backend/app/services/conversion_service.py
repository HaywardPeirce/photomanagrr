import io
import os

from PIL import Image
from sqlalchemy.orm import Session as DBSession

from app.db.utcnow import utcnow
from app.models import Derivative, LibraryRoot, Photo
from app.services import derivative_storage, image_service
from app.services.error_hints import describe_error


def set_processing_state(
    photo: Photo, status: str, stage: str | None = None, error: str | None = None
) -> None:
    photo.processing_status = status
    photo.processing_stage = stage
    photo.processing_error = error
    photo.processing_updated_at = utcnow()


def fail_interrupted_processing(db: DBSession) -> int:
    """Run at startup: the job queue doesn't survive a restart, so photos left
    pending or processing will never be picked up again. Mark them failed
    (with a retry hint) rather than leaving a spinner that never resolves."""
    stuck = db.query(Photo).filter(Photo.processing_status.in_(["pending", "processing"])).all()
    for photo in stuck:
        set_processing_state(
            photo,
            "failed",
            photo.processing_stage,
            "Interrupted by a server restart. Open the photo and use Convert to retry.",
        )
    db.commit()
    return len(stuck)


def absolute_source_path(db: DBSession, photo: Photo) -> str:
    root = db.get(LibraryRoot, photo.library_root_id)
    if root is None:
        raise RuntimeError(f"Library root {photo.library_root_id} for photo {photo.id} not found")
    return os.path.join(root.container_path, photo.relative_path)


def _clear_current_viewable(db: DBSession, photo_id: int) -> None:
    db.query(Derivative).filter(
        Derivative.photo_id == photo_id, Derivative.is_current_viewable
    ).update({"is_current_viewable": False})


def ensure_thumbnail(
    db: DBSession,
    photo: Photo,
    decoded: image_service.DecodedImage | None = None,
    job_id: int | None = None,
) -> Derivative:
    existing = (
        db.query(Derivative)
        .filter(Derivative.photo_id == photo.id, Derivative.kind == "thumbnail")
        .first()
    )
    if existing is not None:
        return existing

    if decoded is None:
        decoded = image_service.decode_source(absolute_source_path(db, photo))
    content, width, height = image_service.make_thumbnail(decoded.array)
    relative_path, _digest = derivative_storage.write_derivative(content, "jpg")

    thumbnail = Derivative(
        photo_id=photo.id,
        kind="thumbnail",
        format="JPEG",
        storage_path=relative_path,
        width=width,
        height=height,
        is_current_viewable=False,
        created_by_job_id=job_id,
    )
    db.add(thumbnail)
    db.commit()
    db.refresh(thumbnail)
    return thumbnail


def ensure_preview(
    db: DBSession,
    photo: Photo,
    decoded: image_service.DecodedImage | None = None,
    max_dim: int = image_service.PREVIEW_MAX_DIM,
) -> Derivative:
    """A capped-resolution, 8-bit JPEG derivative for the editor's live
    canvas preview (Phase 7) -- generated once and cached like a thumbnail,
    just larger. Never used as the authoritative edit source (that's always
    the full-res original or a full-res prior derivative). Normally created
    alongside the viewable conversion (see convert_to_viewable), reusing that
    decode; falls back to decoding from source when called on its own, e.g.
    the editor opening on a photo that was converted before this existed."""
    existing = (
        db.query(Derivative)
        .filter(Derivative.photo_id == photo.id, Derivative.kind == "preview")
        .first()
    )
    if existing is not None:
        return existing

    if decoded is None:
        decoded = image_service.decode_source(absolute_source_path(db, photo))
    content, width, height = image_service.make_thumbnail(decoded.array, max_dim=max_dim)
    relative_path, _digest = derivative_storage.write_derivative(content, "jpg")

    preview = Derivative(
        photo_id=photo.id,
        kind="preview",
        format="JPEG",
        storage_path=relative_path,
        width=width,
        height=height,
        is_current_viewable=False,
    )
    db.add(preview)
    db.commit()
    db.refresh(preview)
    return preview


def convert_to_viewable(
    db: DBSession,
    photo: Photo,
    image_format: str,
    quality: int,
    job_id: int | None = None,
) -> Derivative:
    """Archival -> viewable conversion (Phase 4). Decodes the original at full
    precision, encodes a new compressed derivative, and makes it the photo's
    current viewable derivative. The original file is never touched -- this
    only ever writes into the app-managed derivatives directory.

    Tracks the photo's processing state as it goes: processing while it
    runs, then ready, or failed with a plain-language hint (and re-raised)."""
    set_processing_state(photo, "processing", "convert")
    db.commit()
    try:
        derivative = _convert_to_viewable(db, photo, image_format, quality, job_id)
    except Exception as exc:
        db.rollback()
        set_processing_state(photo, "failed", "convert", describe_error(exc))
        db.commit()
        raise
    set_processing_state(photo, "ready")
    db.commit()
    return derivative


def _convert_to_viewable(
    db: DBSession, photo: Photo, image_format: str, quality: int, job_id: int | None
) -> Derivative:
    decoded = image_service.decode_source(absolute_source_path(db, photo))
    content = image_service.encode_image(decoded.array, image_format, quality)
    ext = image_service.extension_for_format(image_format)
    relative_path, _digest = derivative_storage.write_derivative(content, ext)

    with Image.open(io.BytesIO(content)) as im:
        width, height = im.size

    _clear_current_viewable(db, photo.id)

    derivative = Derivative(
        photo_id=photo.id,
        kind="viewable_conversion",
        parent_derivative_id=None,
        format=image_format.upper(),
        storage_path=relative_path,
        width=width,
        height=height,
        quality=quality,
        is_current_viewable=True,
        created_by_job_id=job_id,
    )
    db.add(derivative)
    db.commit()
    db.refresh(derivative)

    ensure_thumbnail(db, photo, decoded=decoded, job_id=job_id)
    ensure_preview(db, photo, decoded=decoded)
    return derivative
