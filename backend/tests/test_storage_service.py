import os
import time

from PIL import Image

from app.db.session import SessionLocal
from app.models import Derivative, LibraryRoot, Photo
from app.services import conversion_service, storage_service


def _make_photo(tmp_path, name="photo.jpg", is_missing=False):
    photo_path = tmp_path / name
    Image.new("RGB", (4, 4), color=(50, 60, 70)).save(photo_path, format="JPEG")
    db = SessionLocal()
    try:
        root = db.query(LibraryRoot).filter(LibraryRoot.root_key == "TEST").first()
        if root is None:
            root = LibraryRoot(root_key="TEST", label="Test", container_path=str(tmp_path))
            db.add(root)
            db.commit()
            db.refresh(root)
        photo = Photo(
            library_root_id=root.id,
            relative_path=name,
            file_hash=name,
            size_bytes=photo_path.stat().st_size,
            format="JPG",
            is_missing=is_missing,
        )
        db.add(photo)
        db.commit()
        db.refresh(photo)
        return photo.id
    finally:
        db.close()


def test_storage_summary_counts_derivatives(tmp_path):
    photo_id = _make_photo(tmp_path)
    db = SessionLocal()
    try:
        photo = db.get(Photo, photo_id)
        conversion_service.convert_to_viewable(db, photo, "JPEG", 85)

        summary = storage_service.get_storage_summary(db)
        assert summary["derivative_counts"]["viewable_conversion"] == 1
        assert summary["derivative_counts"]["thumbnail"] == 1
        assert summary["derivatives_bytes"] > 0
    finally:
        db.close()


def test_purge_keeps_copies_of_photos_whose_original_is_missing(tmp_path):
    photo_id = _make_photo(tmp_path, is_missing=False)
    db = SessionLocal()
    try:
        photo = db.get(Photo, photo_id)
        conversion_service.convert_to_viewable(db, photo, "JPEG", 85)
        photo.is_missing = True
        db.commit()

        assert storage_service.purge_unused_derivatives(db) == 0
        assert db.query(Derivative).filter(Derivative.photo_id == photo_id).count() == 3
    finally:
        db.close()


def test_purge_deletes_only_old_unreferenced_files(tmp_path):
    from app.services import derivative_storage

    stray_relative, _ = derivative_storage.write_derivative(b"left behind", "jpg")
    fresh_relative, _ = derivative_storage.write_derivative(b"still being saved", "jpg")
    stray = derivative_storage.derivative_absolute_path(stray_relative)
    fresh = derivative_storage.derivative_absolute_path(fresh_relative)
    two_hours_ago = time.time() - 7200
    os.utime(stray, (two_hours_ago, two_hours_ago))

    db = SessionLocal()
    try:
        assert storage_service.get_storage_summary(db)["orphaned_file_count"] == 1
        assert storage_service.purge_unused_derivatives(db) == 1
    finally:
        db.close()
    assert not os.path.exists(stray)
    assert os.path.exists(fresh)


def test_purge_keeps_derivatives_for_present_photos(tmp_path):
    photo_id = _make_photo(tmp_path, is_missing=False)
    db = SessionLocal()
    try:
        photo = db.get(Photo, photo_id)
        conversion_service.convert_to_viewable(db, photo, "JPEG", 85)

        removed = storage_service.purge_unused_derivatives(db)
        assert removed == 0

        remaining = db.query(Derivative).filter(Derivative.photo_id == photo_id).count()
        assert remaining == 3
    finally:
        db.close()


def test_regenerate_thumbnails_replaces_existing(tmp_path):
    from app.services import derivative_storage

    photo_id = _make_photo(tmp_path)
    db = SessionLocal()
    try:
        photo = db.get(Photo, photo_id)
        conversion_service.convert_to_viewable(db, photo, "JPEG", 85)

        count = storage_service.regenerate_thumbnails(db)
        assert count == 1

        # Exactly one thumbnail survives (old one deleted, new one created --
        # content-addressed storage means re-encoding unchanged source data
        # can legitimately produce the same bytes/path, so this checks
        # existence and uniqueness rather than a changed id).
        thumbnails = (
            db.query(Derivative)
            .filter(Derivative.photo_id == photo_id, Derivative.kind == "thumbnail")
            .all()
        )
        assert len(thumbnails) == 1
        assert os.path.isfile(
            derivative_storage.derivative_absolute_path(thumbnails[0].storage_path)
        )
    finally:
        db.close()


def test_regenerate_thumbnails_continues_past_undecodable_photo(tmp_path):
    bad_id = _make_photo(tmp_path, name="a_bad.jpg")
    (tmp_path / "a_bad.jpg").write_bytes(b"not an image")
    good_id = _make_photo(tmp_path, name="b_good.jpg")

    db = SessionLocal()
    try:
        count = storage_service.regenerate_thumbnails(db)
        assert count == 1
        thumbnail_photo_ids = {
            d.photo_id for d in db.query(Derivative).filter(Derivative.kind == "thumbnail")
        }
        assert thumbnail_photo_ids == {good_id}
        assert bad_id not in thumbnail_photo_ids
    finally:
        db.close()
