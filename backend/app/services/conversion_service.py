import io
import os
import time

import numpy as np
import PIL
from PIL import Image
from sqlalchemy.orm import Session as DBSession

from app.db.utcnow import utcnow
from app.models import Derivative, LibraryRoot, Photo
from app.services import derivative_storage, image_service, metadata_service
from app.services.activity import record_ingest
from app.services.error_hints import describe_error

_TOOL = f"Pillow {PIL.__version__}"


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


def current_source_path(db: DBSession, photo: Photo) -> str:
    """The file that shows the photo as it currently looks: its current
    version if it has one (which may be an edit, or a conversion made before
    EXIF orientation was applied), otherwise the original."""
    current = (
        db.query(Derivative)
        .filter(Derivative.photo_id == photo.id, Derivative.is_current_viewable)
        .first()
    )
    if current is not None:
        return derivative_storage.derivative_absolute_path(current.storage_path)
    return absolute_source_path(db, photo)


def ensure_current_preview(db: DBSession, photo: Photo) -> Derivative:
    """The preview of the photo as it currently looks: of its current
    version (so it matches that version exactly, e.g. one converted before
    EXIF orientation was applied), or of the original when nothing's been
    converted yet."""
    current = (
        db.query(Derivative)
        .filter(Derivative.photo_id == photo.id, Derivative.is_current_viewable)
        .first()
    )
    return ensure_preview(db, photo, of=current)


def ensure_thumbnail(
    db: DBSession,
    photo: Photo,
    decoded: image_service.DecodedImage | None = None,
    job_id: int | None = None,
) -> Derivative:
    """The photo's one thumbnail, made from `decoded` or else from the photo
    as it currently looks (see current_source_path), so edits show in it."""
    existing = (
        db.query(Derivative)
        .filter(Derivative.photo_id == photo.id, Derivative.kind == "thumbnail")
        .first()
    )
    if existing is not None:
        return existing

    if decoded is None:
        decoded = image_service.decode_source(current_source_path(db, photo))
    return _write_thumbnail(db, photo, decoded.array, job_id)


def replace_thumbnail(
    db: DBSession, photo: Photo, array: np.ndarray, job_id: int | None = None
) -> Derivative:
    """Swaps the photo's thumbnail for one made from `array` (e.g. a new
    edit). The new row gets a new id, so cached copies of the old one in the
    browser aren't reused."""
    for old in db.query(Derivative).filter(
        Derivative.photo_id == photo.id, Derivative.kind == "thumbnail"
    ):
        path = derivative_storage.derivative_absolute_path(old.storage_path)
        if os.path.isfile(path):
            os.remove(path)
        db.delete(old)
    db.flush()
    return _write_thumbnail(db, photo, array, job_id)


def _write_thumbnail(
    db: DBSession, photo: Photo, array: np.ndarray, job_id: int | None
) -> Derivative:
    content, width, height = image_service.make_thumbnail(array)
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
    of: Derivative | None = None,
) -> Derivative:
    """A capped-resolution, 8-bit JPEG derivative for the editor's live
    canvas preview (Phase 7) -- generated once and cached like a thumbnail,
    just larger. Never used as the authoritative edit source (that's always
    the full-res original or a full-res prior derivative). Normally created
    alongside the viewable conversion (see convert_to_viewable), reusing that
    decode; falls back to decoding from source when called on its own, e.g.
    the editor opening on a photo that was converted before this existed.

    With `of` (a version), it's a preview of that version instead, cached
    per version through parent_derivative_id, so the editor shows the
    version the next edit is applied to. `decoded` is then that version's
    pixels, if the caller already has them."""
    parent_id = of.id if of is not None else None
    existing = (
        db.query(Derivative)
        .filter(
            Derivative.photo_id == photo.id,
            Derivative.kind == "preview",
            Derivative.parent_derivative_id.is_(None)
            if parent_id is None
            else Derivative.parent_derivative_id == parent_id,
        )
        .first()
    )
    if existing is not None:
        return existing

    if decoded is None and of is not None:
        decoded = image_service.decode_source(
            derivative_storage.derivative_absolute_path(of.storage_path)
        )
    elif decoded is None:
        decoded = image_service.decode_source(absolute_source_path(db, photo))
    content, width, height = image_service.make_thumbnail(decoded.array, max_dim=max_dim)
    relative_path, _digest = derivative_storage.write_derivative(content, "jpg")

    preview = Derivative(
        photo_id=photo.id,
        kind="preview",
        parent_derivative_id=parent_id,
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
    trigger: str = "manual",
) -> Derivative:
    """Archival -> viewable conversion (Phase 4). Decodes the original at full
    precision, encodes a new compressed derivative, and makes it the photo's
    current viewable derivative. The original file is never touched -- this
    only ever writes into the app-managed derivatives directory.

    This is the convert/place/verify part of the import pipeline (NOTES.md),
    shared by imports and manual conversions. The photo's processing state
    goes processing -> ready, or failed with a plain-language hint (and the
    error is re-raised)."""
    set_processing_state(photo, "processing", "convert")
    db.commit()
    source = {"format": photo.format, "sizeBytes": photo.size_bytes, "bitDepth": photo.bit_depth}
    params = {"format": image_format.upper(), "quality": quality}
    started = time.perf_counter()
    try:
        derivative, metadata_error = _convert_to_viewable(db, photo, image_format, quality, job_id)
    except Exception as exc:
        db.rollback()
        record_ingest(
            db,
            "convert",
            "failed",
            f"Couldn't convert {photo.relative_path}",
            run_id=job_id,
            trigger=trigger,
            photo=photo,
            processing_status="failed",
            error=describe_error(exc),
            data={
                "input": source,
                "params": params,
                "tool": _TOOL,
                "exception": f"{type(exc).__name__}: {exc}",
            },
        )
        raise
    duration_ms = round((time.perf_counter() - started) * 1000, 1)
    output_bytes = _file_size(derivative.storage_path)
    record_ingest(
        db,
        "convert",
        "ok",
        f"Converted {photo.format} ({_mb(photo.size_bytes)}) to {derivative.format}"
        f" ({_mb(output_bytes)})",
        run_id=job_id,
        trigger=trigger,
        photo=photo,
        data={
            "input": source,
            "output": {
                "format": derivative.format,
                "sizeBytes": output_bytes,
                "width": derivative.width,
                "height": derivative.height,
            },
            "params": params,
            "tool": _TOOL,
            "durationMs": duration_ms,
            "metadata": f"not written: {metadata_error}" if metadata_error else "written",
        },
    )

    missing = [
        kind
        for kind in ("thumbnail", "preview")
        if not any(
            d.kind == kind and _file_size(d.storage_path) is not None
            for d in db.query(Derivative).filter(Derivative.photo_id == photo.id)
        )
    ]
    if missing:
        record_ingest(
            db,
            "verify",
            "failed",
            f"Missing {' and '.join(missing)} after converting {photo.relative_path}",
            run_id=job_id,
            trigger=trigger,
            photo=photo,
            processing_status="failed",
            error=f"The {' and '.join(missing)} wasn't written. Try converting again.",
            data={"check": "derivatives exist", "expected": ["thumbnail", "preview"]},
        )
        return derivative

    record_ingest(
        db,
        "place",
        "ok",
        f"Saved the {derivative.format} copy to {derivative.storage_path}",
        run_id=job_id,
        trigger=trigger,
        photo=photo,
        processing_status="ready",
        data={
            "path": derivative.storage_path,
            "mode": "write",
            "bytes": output_bytes,
            "derivativeId": derivative.id,
        },
    )
    return derivative


def _file_size(storage_path: str) -> int | None:
    try:
        return os.path.getsize(derivative_storage.derivative_absolute_path(storage_path))
    except OSError:
        return None


def _mb(size: int | None) -> str:
    if size is None:
        return "unknown size"
    return f"{size / 1_000_000:.1f} MB" if size >= 1_000_000 else f"{size / 1000:.0f} KB"


def _convert_to_viewable(
    db: DBSession, photo: Photo, image_format: str, quality: int, job_id: int | None
) -> tuple[Derivative, str | None]:
    """Returns the new derivative and, if its metadata couldn't be written,
    why (the copy is still kept)."""
    source_path = absolute_source_path(db, photo)
    decoded = image_service.decode_source(source_path)
    content = image_service.encode_image(decoded.array, image_format, quality)
    ext = image_service.extension_for_format(image_format)
    content, metadata_error = metadata_service.embed_for_photo(db, content, ext, photo, source_path)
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

    # This is now the current version, so the thumbnail follows it -- a
    # re-convert of an edited photo would otherwise keep the edit's thumbnail.
    replace_thumbnail(db, photo, decoded.array, job_id)
    ensure_preview(db, photo, decoded=decoded, of=derivative)
    return derivative, metadata_error
