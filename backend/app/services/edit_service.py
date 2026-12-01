import io
import json

from PIL import Image
from sqlalchemy.orm import Session as DBSession

from app.models import Derivative, Photo
from app.services import (
    conversion_service,
    derivative_storage,
    image_service,
    metadata_service,
    settings_service,
)


def render_edit(
    db: DBSession,
    photo: Photo,
    base_derivative_id: int | None,
    ops: list[dict],
    job_id: int | None = None,
) -> Derivative:
    """Non-destructive edit render (Phase 7): loads the base (a prior
    derivative, or the original if base_derivative_id is None) at full
    resolution/bit-depth, applies `ops` via image_service.apply_ops, and
    writes a new derivative whose parent_derivative_id/ops_json record the
    lineage -- the History tab walks this chain, and a later edit can branch
    from any node in it, not just the latest."""
    original = metadata_service.original_path(db, photo)
    if base_derivative_id is not None:
        base_derivative = db.get(Derivative, base_derivative_id)
        if base_derivative is None:
            raise RuntimeError(f"Derivative {base_derivative_id} not found")
        base_path = derivative_storage.derivative_absolute_path(base_derivative.storage_path)
        decoded = image_service.decode_source(base_path)
    else:
        base_path = conversion_service.absolute_source_path(db, photo)
        decoded = image_service.decode_source(base_path)

    edited_array = image_service.apply_ops(decoded.array, ops)

    app_settings = settings_service.get_app_settings(db)
    image_format = app_settings.default_convert_format
    quality = app_settings.default_convert_quality
    content = image_service.encode_image(edited_array, image_format, quality)
    ext = image_service.extension_for_format(image_format)
    # The original's metadata, or the base copy's if the original is gone.
    content, _error = metadata_service.embed_for_photo(
        db, content, ext, photo, original or base_path
    )
    relative_path, _digest = derivative_storage.write_derivative(content, ext)

    with Image.open(io.BytesIO(content)) as im:
        width, height = im.size

    db.query(Derivative).filter(
        Derivative.photo_id == photo.id, Derivative.is_current_viewable
    ).update({"is_current_viewable": False})

    derivative = Derivative(
        photo_id=photo.id,
        kind="edit_render",
        parent_derivative_id=base_derivative_id,
        format=image_format.upper(),
        storage_path=relative_path,
        width=width,
        height=height,
        quality=quality,
        ops_json=json.dumps(ops),
        is_current_viewable=True,
        created_by_job_id=job_id,
    )
    db.add(derivative)
    db.commit()
    db.refresh(derivative)
    # The grid and album covers show the thumbnail, so it follows the edit.
    # (The editor's preview follows on its own: see ensure_preview's `of`.)
    conversion_service.replace_thumbnail(db, photo, edited_array, job_id)
    return derivative
