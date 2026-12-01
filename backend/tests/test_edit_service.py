from PIL import Image

from app.db.session import SessionLocal
from app.models import Derivative, LibraryRoot, Photo
from app.services import edit_service


def _make_photo(tmp_path):
    photo_path = tmp_path / "negative.jpg"
    Image.new("RGB", (8, 8), color=(200, 50, 50)).save(photo_path, format="JPEG")

    db = SessionLocal()
    try:
        root = LibraryRoot(root_key="TEST", label="Test", container_path=str(tmp_path))
        db.add(root)
        db.commit()
        db.refresh(root)

        photo = Photo(
            library_root_id=root.id,
            relative_path="negative.jpg",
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


def test_render_edit_from_original_creates_edit_render_derivative(tmp_path):
    photo_id = _make_photo(tmp_path)
    db = SessionLocal()
    try:
        photo = db.get(Photo, photo_id)
        derivative = edit_service.render_edit(db, photo, None, [{"op": "invert"}])

        assert derivative.kind == "edit_render"
        assert derivative.parent_derivative_id is None
        assert derivative.is_current_viewable is True
        assert derivative.ops_json == '[{"op": "invert"}]'
    finally:
        db.close()


def test_render_edit_from_prior_derivative_records_lineage(tmp_path):
    photo_id = _make_photo(tmp_path)
    db = SessionLocal()
    try:
        photo = db.get(Photo, photo_id)
        first = edit_service.render_edit(db, photo, None, [{"op": "invert"}])
        second = edit_service.render_edit(
            db, photo, first.id, [{"op": "brightness", "amount": 0.1}]
        )

        assert second.parent_derivative_id == first.id
        db.refresh(first)
        assert first.is_current_viewable is False
        assert second.is_current_viewable is True
    finally:
        db.close()


def test_render_edit_can_branch_from_non_latest_derivative(tmp_path):
    photo_id = _make_photo(tmp_path)
    db = SessionLocal()
    try:
        photo = db.get(Photo, photo_id)
        original_convert = edit_service.render_edit(db, photo, None, [{"op": "invert"}])
        edit_service.render_edit(
            db, photo, original_convert.id, [{"op": "brightness", "amount": 0.1}]
        )

        # Branch a second edit off the FIRST derivative, not the latest one --
        # non-linear lineage, matching the History tab's "re-edit from any node".
        branch = edit_service.render_edit(
            db, photo, original_convert.id, [{"op": "contrast", "amount": 0.2}]
        )
        assert branch.parent_derivative_id == original_convert.id

        versions = (
            db.query(Derivative)
            .filter(Derivative.photo_id == photo_id, Derivative.kind != "thumbnail")
            .all()
        )
        # original_convert + 2 edits (each edit also replaces the thumbnail)
        assert len(versions) == 3
    finally:
        db.close()
