from PIL import Image

from app.db.session import SessionLocal
from app.models import Derivative, LibraryRoot, Photo
from app.services import conversion_service


def _make_photo(tmp_path):
    photo_path = tmp_path / "photo.jpg"
    Image.new("RGB", (4, 4), color=(120, 60, 200)).save(photo_path, format="JPEG")

    db = SessionLocal()
    try:
        root = LibraryRoot(root_key="TEST", label="Test", container_path=str(tmp_path))
        db.add(root)
        db.commit()
        db.refresh(root)

        photo = Photo(
            library_root_id=root.id,
            relative_path="photo.jpg",
            file_hash="abc123",
            size_bytes=photo_path.stat().st_size,
            format="JPG",
        )
        db.add(photo)
        db.commit()
        db.refresh(photo)
        return photo.id
    finally:
        db.close()


def test_convert_to_viewable_creates_derivative_thumbnail_and_preview(tmp_path):
    photo_id = _make_photo(tmp_path)
    db = SessionLocal()
    try:
        photo = db.get(Photo, photo_id)
        derivative = conversion_service.convert_to_viewable(db, photo, "JPEG", 85)

        assert derivative.kind == "viewable_conversion"
        assert derivative.is_current_viewable is True
        assert derivative.format == "JPEG"
        assert derivative.width == 4
        assert derivative.height == 4

        all_derivatives = db.query(Derivative).filter(Derivative.photo_id == photo_id).all()
        kinds = {d.kind for d in all_derivatives}
        assert kinds == {"viewable_conversion", "thumbnail", "preview"}
    finally:
        db.close()


def test_reconvert_clears_prior_current_viewable(tmp_path):
    photo_id = _make_photo(tmp_path)
    db = SessionLocal()
    try:
        photo = db.get(Photo, photo_id)
        first = conversion_service.convert_to_viewable(db, photo, "JPEG", 85)
        second = conversion_service.convert_to_viewable(db, photo, "JPEG", 50)

        db.refresh(first)
        db.refresh(second)
        assert first.is_current_viewable is False
        assert second.is_current_viewable is True

        current_count = (
            db.query(Derivative)
            .filter(Derivative.photo_id == photo_id, Derivative.is_current_viewable)
            .count()
        )
        assert current_count == 1
    finally:
        db.close()


def _thumbnails(db, photo_id):
    return (
        db.query(Derivative)
        .filter(Derivative.photo_id == photo_id, Derivative.kind == "thumbnail")
        .all()
    )


def test_reconvert_replaces_the_one_thumbnail(tmp_path):
    """A conversion becomes the current version, so the thumbnail follows it
    (e.g. a re-convert of an edited photo drops the edit's thumbnail)."""
    photo_id = _make_photo(tmp_path)
    db = SessionLocal()
    try:
        photo = db.get(Photo, photo_id)
        conversion_service.convert_to_viewable(db, photo, "JPEG", 85)
        (first,) = _thumbnails(db, photo_id)
        first_id = first.id
        conversion_service.convert_to_viewable(db, photo, "JPEG", 50)

        thumbnails = _thumbnails(db, photo_id)
        assert len(thumbnails) == 1
        assert thumbnails[0].id != first_id
    finally:
        db.close()
