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


def test_convert_reuses_existing_thumbnail(tmp_path):
    photo_id = _make_photo(tmp_path)
    db = SessionLocal()
    try:
        photo = db.get(Photo, photo_id)
        conversion_service.convert_to_viewable(db, photo, "JPEG", 85)
        conversion_service.convert_to_viewable(db, photo, "JPEG", 50)

        thumbnails = (
            db.query(Derivative)
            .filter(Derivative.photo_id == photo_id, Derivative.kind == "thumbnail")
            .all()
        )
        assert len(thumbnails) == 1
    finally:
        db.close()
