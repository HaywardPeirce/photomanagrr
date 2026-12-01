import base64
import os
from datetime import datetime

from PIL import Image

from app.db.session import SessionLocal
from app.models import Derivative, LibraryRoot, Photo
from app.services import scan_service

# A minimal valid 1x1 pixel JPEG -- enough for exiftool to report a real
# ImageWidth/ImageHeight without pulling in an image library just for tests.
_MINIMAL_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a"
    "HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIy"
    "MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAABAAEDASIAAhEB"
    "AxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAn/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFQEBAQAA"
    "AAAAAAAAAAAAAAAAAAX/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIRAxEAPwCdABmX/9k="
)


def _make_root(tmp_path, db) -> LibraryRoot:
    root = LibraryRoot(root_key="TEST", label="Test", container_path=str(tmp_path))
    db.add(root)
    db.commit()
    db.refresh(root)
    return root


def test_scan_finds_new_photo(tmp_path):
    (tmp_path / "photo.jpg").write_bytes(_MINIMAL_JPEG)
    db = SessionLocal()
    try:
        root = _make_root(tmp_path, db)
        scan_service.scan_library_root(db, root)
        photos = db.query(Photo).filter(Photo.library_root_id == root.id).all()
        assert len(photos) == 1
        assert photos[0].relative_path == "photo.jpg"
        assert photos[0].format == "JPG"
        assert not photos[0].is_missing
        assert root.photo_count == 1
        assert root.last_scan_at is not None
    finally:
        db.close()


def test_scan_ignores_unsupported_extensions(tmp_path):
    (tmp_path / "photo.jpg").write_bytes(_MINIMAL_JPEG)
    (tmp_path / "notes.txt").write_text("not a photo")
    db = SessionLocal()
    try:
        root = _make_root(tmp_path, db)
        scan_service.scan_library_root(db, root)
        photos = db.query(Photo).filter(Photo.library_root_id == root.id).all()
        assert len(photos) == 1
    finally:
        db.close()


def test_scan_ignores_hidden_and_appledouble_files(tmp_path):
    (tmp_path / "photo.jpg").write_bytes(_MINIMAL_JPEG)
    # macOS AppleDouble metadata: keeps the image's extension, isn't an image.
    (tmp_path / "._photo.jpg").write_bytes(b"\x00\x05\x16\x07Mac OS X")
    (tmp_path / ".hidden.jpg").write_bytes(_MINIMAL_JPEG)
    db = SessionLocal()
    try:
        root = _make_root(tmp_path, db)
        scan_service.scan_library_root(db, root)
        photos = db.query(Photo).filter(Photo.library_root_id == root.id).all()
        assert [p.relative_path for p in photos] == ["photo.jpg"]
    finally:
        db.close()


def test_scan_flags_missing_files_without_deleting_row(tmp_path):
    photo_path = tmp_path / "photo.jpg"
    photo_path.write_bytes(_MINIMAL_JPEG)
    db = SessionLocal()
    try:
        root = _make_root(tmp_path, db)
        scan_service.scan_library_root(db, root)

        os.remove(photo_path)
        scan_service.scan_library_root(db, root)

        photos = db.query(Photo).filter(Photo.library_root_id == root.id).all()
        assert len(photos) == 1
        assert photos[0].is_missing
        assert root.photo_count == 0
    finally:
        db.close()


def test_scan_reflags_missing_photo_that_reappears(tmp_path):
    photo_path = tmp_path / "photo.jpg"
    photo_path.write_bytes(_MINIMAL_JPEG)
    db = SessionLocal()
    try:
        root = _make_root(tmp_path, db)
        scan_service.scan_library_root(db, root)
        os.remove(photo_path)
        scan_service.scan_library_root(db, root)

        photo_path.write_bytes(_MINIMAL_JPEG)
        scan_service.scan_library_root(db, root)

        photo = db.query(Photo).filter(Photo.library_root_id == root.id).first()
        assert not photo.is_missing
    finally:
        db.close()


def test_scan_skips_rehash_when_unchanged(tmp_path):
    photo_path = tmp_path / "photo.jpg"
    photo_path.write_bytes(_MINIMAL_JPEG)
    db = SessionLocal()
    try:
        root = _make_root(tmp_path, db)
        scan_service.scan_library_root(db, root)
        photo = db.query(Photo).filter(Photo.library_root_id == root.id).first()
        first_hash = photo.file_hash

        scan_service.scan_library_root(db, root)
        db.refresh(photo)
        assert photo.file_hash == first_hash
        assert not photo.is_missing
    finally:
        db.close()


def test_scan_returns_ids_of_new_photos_needing_conversion(tmp_path):
    Image.new("RGB", (4, 4), color=(120, 60, 200)).save(tmp_path / "photo.jpg", format="JPEG")
    db = SessionLocal()
    try:
        root = _make_root(tmp_path, db)
        photo_ids = scan_service.scan_library_root(db, root)
        photo = db.query(Photo).filter(Photo.library_root_id == root.id).first()

        assert photo_ids == [photo.id]
        # Conversion itself is not scan's job anymore -- the caller (the scan
        # job handler) enqueues a separate 'import_convert' job for these ids.
        derivatives = db.query(Derivative).filter(Derivative.photo_id == photo.id).all()
        assert derivatives == []
    finally:
        db.close()


def test_scan_returns_no_ids_for_unchanged_photo(tmp_path):
    Image.new("RGB", (4, 4), color=(120, 60, 200)).save(tmp_path / "photo.jpg", format="JPEG")
    db = SessionLocal()
    try:
        root = _make_root(tmp_path, db)
        first_ids = scan_service.scan_library_root(db, root)
        assert len(first_ids) == 1

        second_ids = scan_service.scan_library_root(db, root)
        assert second_ids == []
    finally:
        db.close()


def test_scan_returns_id_of_undecodable_file_for_the_conversion_job_to_handle(tmp_path):
    (tmp_path / "broken.jpg").write_bytes(b"not actually a jpeg")
    db = SessionLocal()
    try:
        root = _make_root(tmp_path, db)
        photo_ids = scan_service.scan_library_root(db, root)

        photo = db.query(Photo).filter(Photo.library_root_id == root.id).first()
        assert photo is not None
        assert photo.relative_path == "broken.jpg"
        # scan_library_root doesn't decode pixels, so it can't know this file
        # is undecodable -- it queues it for conversion like anything else;
        # _handle_import_convert is what's responsible for skipping it gracefully.
        assert photo_ids == [photo.id]
    finally:
        db.close()


def test_scan_manual_capture_date_survives_rescan(tmp_path):
    photo_path = tmp_path / "photo.jpg"
    photo_path.write_bytes(_MINIMAL_JPEG)
    db = SessionLocal()
    try:
        root = _make_root(tmp_path, db)
        scan_service.scan_library_root(db, root)
        photo = db.query(Photo).filter(Photo.library_root_id == root.id).first()

        manual_date = datetime(1999, 1, 1)
        photo.capture_date = manual_date
        photo.capture_date_source = "manual"
        # Touch the file so its hash changes and a re-scan actually re-processes it.
        photo_path.write_bytes(_MINIMAL_JPEG + b"\x00")
        db.commit()

        scan_service.scan_library_root(db, root)
        db.refresh(photo)
        assert photo.capture_date == manual_date
        assert photo.capture_date_source == "manual"
    finally:
        db.close()


def test_scan_raises_on_missing_root_path(tmp_path):
    db = SessionLocal()
    try:
        root = LibraryRoot(
            root_key="GONE", label="Gone", container_path=str(tmp_path / "does-not-exist")
        )
        db.add(root)
        db.commit()
        db.refresh(root)
        try:
            scan_service.scan_library_root(db, root)
            raise AssertionError("expected RuntimeError")
        except RuntimeError:
            pass
    finally:
        db.close()


def test_scan_follows_a_moved_folder_by_content(tmp_path):
    (tmp_path / "1974").mkdir()
    (tmp_path / "1974" / "slide.jpg").write_bytes(_MINIMAL_JPEG)
    db = SessionLocal()
    try:
        root = _make_root(tmp_path, db)
        scan_service.scan_library_root(db, root)
        photo = db.query(Photo).one()
        photo.notes = "Grandma's house"
        db.commit()

        os.rename(tmp_path / "1974", tmp_path / "1974 Christmas")
        new_ids = scan_service.scan_library_root(db, root)

        photos = db.query(Photo).all()
        assert len(photos) == 1
        assert photos[0].id == photo.id
        assert photos[0].relative_path == os.path.join("1974 Christmas", "slide.jpg")
        assert photos[0].notes == "Grandma's house"
        assert not photos[0].is_missing
        assert new_ids == []  # same content, nothing to re-convert
    finally:
        db.close()


def test_scan_follows_a_photo_already_flagged_missing(tmp_path):
    (tmp_path / "a.jpg").write_bytes(_MINIMAL_JPEG)
    db = SessionLocal()
    try:
        root = _make_root(tmp_path, db)
        scan_service.scan_library_root(db, root)
        os.remove(tmp_path / "a.jpg")
        scan_service.scan_library_root(db, root)

        (tmp_path / "b.jpg").write_bytes(_MINIMAL_JPEG)
        scan_service.scan_library_root(db, root)

        photo = db.query(Photo).one()
        assert photo.relative_path == "b.jpg"
        assert not photo.is_missing
    finally:
        db.close()


def test_scan_treats_a_copy_as_a_new_photo_when_the_original_is_still_there(tmp_path):
    (tmp_path / "a.jpg").write_bytes(_MINIMAL_JPEG)
    db = SessionLocal()
    try:
        root = _make_root(tmp_path, db)
        scan_service.scan_library_root(db, root)
        (tmp_path / "copy.jpg").write_bytes(_MINIMAL_JPEG)
        scan_service.scan_library_root(db, root)

        paths = sorted(p.relative_path for p in db.query(Photo))
        assert paths == ["a.jpg", "copy.jpg"]
        assert not any(p.is_missing for p in db.query(Photo))
    finally:
        db.close()


def test_scan_does_not_guess_when_a_move_is_ambiguous(tmp_path):
    (tmp_path / "a.jpg").write_bytes(_MINIMAL_JPEG)
    db = SessionLocal()
    try:
        root = _make_root(tmp_path, db)
        scan_service.scan_library_root(db, root)
        original_id = db.query(Photo).one().id

        os.remove(tmp_path / "a.jpg")
        (tmp_path / "b.jpg").write_bytes(_MINIMAL_JPEG)
        (tmp_path / "c.jpg").write_bytes(_MINIMAL_JPEG)
        scan_service.scan_library_root(db, root)

        original = db.get(Photo, original_id)
        assert original.relative_path == "a.jpg"
        assert original.is_missing
        new_paths = sorted(p.relative_path for p in db.query(Photo).filter(Photo.id != original_id))
        assert new_paths == ["b.jpg", "c.jpg"]
    finally:
        db.close()
