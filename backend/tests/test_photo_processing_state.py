import errno

import pytest
from PIL import Image, UnidentifiedImageError

from app.db.session import SessionLocal
from app.models import LibraryRoot, Photo
from app.services import conversion_service, scan_service
from app.services.error_hints import describe_error


def _make_root(tmp_path) -> int:
    db = SessionLocal()
    try:
        existing = db.query(LibraryRoot).filter(LibraryRoot.root_key == "TEST").first()
        if existing is not None:
            return existing.id
        root = LibraryRoot(root_key="TEST", label="Test", container_path=str(tmp_path))
        db.add(root)
        db.commit()
        return root.id
    finally:
        db.close()


def _make_photo(tmp_path, name="photo.jpg", valid=True, **fields) -> int:
    path = tmp_path / name
    if valid:
        Image.new("RGB", (4, 4), color=(120, 60, 200)).save(path, format="JPEG")
    else:
        path.write_bytes(b"not an image")
    root_id = _make_root(tmp_path)
    db = SessionLocal()
    try:
        photo = Photo(
            library_root_id=root_id,
            relative_path=name,
            file_hash=name,
            size_bytes=path.stat().st_size,
            format="JPG",
            **fields,
        )
        db.add(photo)
        db.commit()
        return photo.id
    finally:
        db.close()


def _photo(photo_id) -> Photo:
    db = SessionLocal()
    try:
        return db.get(Photo, photo_id)
    finally:
        db.close()


def test_scan_marks_new_photos_pending(tmp_path):
    Image.new("RGB", (4, 4)).save(tmp_path / "a.jpg", format="JPEG")
    root_id = _make_root(tmp_path)
    db = SessionLocal()
    try:
        scan_service.scan_library_root(db, db.get(LibraryRoot, root_id))
        photo = db.query(Photo).one()
        assert (photo.processing_status, photo.processing_stage) == ("pending", "convert")
    finally:
        db.close()


def test_rescan_leaves_unchanged_photo_status_alone(tmp_path):
    Image.new("RGB", (4, 4)).save(tmp_path / "a.jpg", format="JPEG")
    root_id = _make_root(tmp_path)
    db = SessionLocal()
    try:
        root = db.get(LibraryRoot, root_id)
        scan_service.scan_library_root(db, root)
        photo = db.query(Photo).one()
        conversion_service.set_processing_state(photo, "ready")
        db.commit()
        scan_service.scan_library_root(db, root)
        db.refresh(photo)
        assert photo.processing_status == "ready"
    finally:
        db.close()


def test_successful_conversion_marks_ready(tmp_path):
    photo_id = _make_photo(tmp_path, processing_status="pending", processing_stage="convert")
    db = SessionLocal()
    try:
        conversion_service.convert_to_viewable(db, db.get(Photo, photo_id), "JPEG", 85)
    finally:
        db.close()
    photo = _photo(photo_id)
    assert photo.processing_status == "ready"
    assert photo.processing_stage is None
    assert photo.processing_error is None


def test_failed_conversion_marks_failed_with_hint_and_reraises(tmp_path):
    photo_id = _make_photo(tmp_path, valid=False, processing_status="pending")
    db = SessionLocal()
    try:
        with pytest.raises(UnidentifiedImageError):
            conversion_service.convert_to_viewable(db, db.get(Photo, photo_id), "JPEG", 85)
    finally:
        db.close()
    photo = _photo(photo_id)
    assert photo.processing_status == "failed"
    assert photo.processing_stage == "convert"
    assert photo.processing_error == "Unsupported or corrupt image file."


def test_startup_fails_photos_left_pending_or_processing(tmp_path):
    pending_id = _make_photo(tmp_path, name="a.jpg", processing_status="pending")
    ready_id = _make_photo(tmp_path, name="b.jpg", processing_status="ready")
    db = SessionLocal()
    try:
        assert conversion_service.fail_interrupted_processing(db) == 1
    finally:
        db.close()
    assert _photo(pending_id).processing_status == "failed"
    assert "server restart" in _photo(pending_id).processing_error
    assert _photo(ready_id).processing_status == "ready"


def test_photo_api_exposes_processing_state(client, tmp_path):
    photo_id = _make_photo(
        tmp_path, processing_status="failed", processing_error="Unsupported or corrupt image file."
    )
    body = client.get(f"/api/photos/{photo_id}").json()
    assert body["processing_status"] == "failed"
    assert body["processing_error"] == "Unsupported or corrupt image file."


@pytest.mark.parametrize(
    ("exc", "hint"),
    [
        (UnidentifiedImageError("x"), "Unsupported or corrupt image file."),
        (FileNotFoundError(errno.ENOENT, "nope"), "File not found inside the container."),
        (PermissionError(errno.EACCES, "nope"), "Permission denied reading the file."),
        (RuntimeError("something odd"), "something odd"),
    ],
)
def test_describe_error(exc, hint):
    assert describe_error(exc).startswith(hint)
