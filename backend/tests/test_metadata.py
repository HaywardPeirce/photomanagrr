import json
import os
import shutil
import subprocess
import time
from datetime import datetime

import pytest
from PIL import Image

from app.db.session import SessionLocal
from app.models import Activity, Album, AlbumPhoto, Derivative, Job, LibraryRoot, Person, Photo
from app.services import conversion_service, derivative_storage, job_queue

pytestmark = pytest.mark.skipif(shutil.which("exiftool") is None, reason="exiftool not installed")


def _tags(path) -> dict:
    out = subprocess.run(
        ["exiftool", "-json", "-G1", "-n", str(path)], capture_output=True, text=True, check=True
    )
    return json.loads(out.stdout)[0]


def _make_photo(tmp_path, name="photo.jpg", exif_args=(), **fields) -> int:
    path = tmp_path / name
    Image.new("RGB", (8, 6), color=(90, 120, 150)).save(path, format="JPEG")
    if exif_args:
        subprocess.run(["exiftool", "-q", "-overwrite_original", *exif_args, str(path)], check=True)
    db = SessionLocal()
    try:
        root = db.query(LibraryRoot).first()
        if root is None:
            root = LibraryRoot(root_key="TEST", label="Test", container_path=str(tmp_path))
            db.add(root)
            db.commit()
        photo = Photo(
            library_root_id=root.id,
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


def _current_copy(photo_id: int) -> Derivative:
    db = SessionLocal()
    try:
        return (
            db.query(Derivative)
            .filter(Derivative.photo_id == photo_id, Derivative.is_current_viewable)
            .one()
        )
    finally:
        db.close()


def _convert(photo_id: int, image_format="JPEG") -> Derivative:
    db = SessionLocal()
    try:
        conversion_service.convert_to_viewable(db, db.get(Photo, photo_id), image_format, 85)
    finally:
        db.close()
    return _current_copy(photo_id)


def _wait_for_jobs(timeout=15):
    db = SessionLocal()
    try:
        deadline = time.time() + timeout
        while time.time() < deadline:
            db.expire_all()
            if not db.query(Job).filter(Job.status.in_(job_queue.ACTIVE_STATUSES)).count():
                return
            time.sleep(0.1)
        raise AssertionError("jobs didn't finish")
    finally:
        db.close()


@pytest.mark.parametrize("image_format", ["JPEG", "AVIF"])
def test_copy_keeps_the_originals_metadata(tmp_path, image_format):
    photo_id = _make_photo(
        tmp_path,
        exif_args=[
            "-DateTimeOriginal=1974:07:04 12:00:00",
            "-Make=Kodak",
            "-Model=Instamatic",
            "-XMP:Description=Lake trip",
            "-GPSLatitude=49.28",
            "-GPSLatitudeRef=N",
            "-Orientation#=6",
        ],
        capture_date=datetime(1974, 7, 4, 12, 0),
        capture_date_source="exif",
    )
    copy = _convert(photo_id, image_format)
    tags = _tags(derivative_storage.derivative_absolute_path(copy.storage_path))

    assert tags["ExifIFD:DateTimeOriginal"] == "1974:07:04 12:00:00"
    assert tags["IFD0:Make"] == "Kodak"
    assert tags["IFD0:Model"] == "Instamatic"
    assert tags["XMP-dc:Description"] == "Lake trip"
    assert tags["GPS:GPSLatitude"] == pytest.approx(49.28)
    # Stored upright and converted to sRGB, so neither is copied.
    assert "IFD0:Orientation" not in tags
    assert tags["ICC-header:ColorSpaceData"].strip() == "RGB"
    assert "sRGB" in tags["ICC_Profile:ProfileDescription"]


def test_photomanagrr_details_are_written_and_fallback_dates_are_not(client, tmp_path):
    dated = _make_photo(
        tmp_path,
        "dated.jpg",
        capture_date=datetime(1981, 12, 25, 9, 30),
        capture_date_source="manual",
        location_city="Kelowna",
        location_country="Canada",
        location_lat=49.88,
        location_lng=-119.49,
        notes="Christmas morning",
    )
    undated = _make_photo(
        tmp_path, "undated.jpg", capture_date=datetime(2026, 1, 2), capture_date_source="file_mtime"
    )
    db = SessionLocal()
    try:
        grandma = Person(name="Grandma")
        db.add(grandma)
        db.commit()
        grandma_id = grandma.id
    finally:
        db.close()
    client.post(f"/api/photos/{dated}/tags/christmas")
    client.post(f"/api/photos/{dated}/people/{grandma_id}")
    _wait_for_jobs()

    tags = _tags(derivative_storage.derivative_absolute_path(_convert(dated).storage_path))
    assert tags["ExifIFD:DateTimeOriginal"] == "1981:12:25 09:30:00"
    assert tags["XMP-photoshop:City"] == "Kelowna"
    assert tags["IPTC:Country-PrimaryLocationName"] == "Canada"
    assert tags["GPS:GPSLatitude"] == pytest.approx(49.88)
    assert tags["GPS:GPSLongitude"] == pytest.approx(119.49)
    assert tags["GPS:GPSLongitudeRef"] == "W"
    assert tags["XMP-dc:Description"] == "Christmas morning"
    assert sorted(tags["XMP-dc:Subject"]) == ["Grandma", "christmas"]
    assert tags["XMP-iptcExt:PersonInImage"] == "Grandma"

    tags = _tags(derivative_storage.derivative_absolute_path(_convert(undated).storage_path))
    assert "ExifIFD:DateTimeOriginal" not in tags


def test_changing_details_rewrites_existing_copies_and_repoints_plex(client, tmp_path):
    photo_id = _make_photo(tmp_path)
    before = _convert(photo_id)
    old_file = derivative_storage.derivative_absolute_path(before.storage_path)
    album_id = client.post("/api/albums", json={"name": "Trips", "mode": "plex_visible"}).json()[
        "id"
    ]
    client.post(f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [photo_id]})
    _wait_for_jobs()

    client.patch(
        f"/api/photos/{photo_id}",
        json={"capture_date": "1990-05-01T10:00:00", "notes": "Graduation"},
    )
    _wait_for_jobs()

    after = _current_copy(photo_id)
    assert after.id == before.id  # same version, new file
    assert after.storage_path != before.storage_path
    assert not os.path.exists(old_file)
    tags = _tags(derivative_storage.derivative_absolute_path(after.storage_path))
    assert tags["ExifIFD:DateTimeOriginal"] == "1990:05:01 10:00:00"
    assert tags["XMP-dc:Description"] == "Graduation"

    db = SessionLocal()
    try:
        link = db.get(AlbumPhoto, (album_id, photo_id)).exported_symlink_path
        assert os.path.realpath(link) == derivative_storage.derivative_absolute_path(
            after.storage_path
        )
        (entry,) = db.query(Activity).filter(Activity.action == "metadata_written").all()
        assert entry.message == "Updated 1 converted copy"
    finally:
        db.close()


def test_rewrite_works_when_the_original_is_gone(tmp_path):
    from app.services import metadata_service

    photo_id = _make_photo(tmp_path, exif_args=["-Make=Kodak"])
    _convert(photo_id)
    os.remove(tmp_path / "photo.jpg")
    db = SessionLocal()
    try:
        photo = db.get(Photo, photo_id)
        photo.is_missing = True
        photo.notes = "Only the copy is left"
        db.commit()
        assert metadata_service.sync_photo_metadata(db, photo) == 1
    finally:
        db.close()
    tags = _tags(derivative_storage.derivative_absolute_path(_current_copy(photo_id).storage_path))
    assert tags["IFD0:Make"] == "Kodak"  # kept from the copy's own metadata
    assert "sRGB" in tags["ICC_Profile:ProfileDescription"]
    assert tags["XMP-dc:Description"] == "Only the copy is left"


def test_write_metadata_backfill_endpoint(client, tmp_path):
    photo_id = _make_photo(tmp_path)
    _convert(photo_id)
    job = client.post("/api/settings/storage/write-metadata").json()
    assert job["type"] == "metadata_sync"
    _wait_for_jobs()
    db = SessionLocal()
    try:
        assert json.loads(db.get(Job, job["id"]).params_json) == {"photo_ids": [photo_id]}
    finally:
        db.close()


def test_album_export_links_conversions_and_skips_missing_photos(client, tmp_path):
    present = _make_photo(tmp_path, "present.jpg")
    gone = _make_photo(tmp_path, "gone.jpg", is_missing=True)
    album_id = client.post("/api/albums", json={"name": "Mixed"}).json()["id"]
    client.post(f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [present, gone]})
    client.post(f"/api/albums/{album_id}/mode", json={"mode": "plex_visible"})
    _wait_for_jobs()

    db = SessionLocal()
    try:
        job = db.query(Job).filter(Job.type == "album_export").one()
        assert job.status == "done"
        assert "Converting present.jpg (no converted copy yet)" in job.log_text
        assert "[skipped] gone.jpg: original missing, no converted copy" in job.log_text
        album = db.get(Album, album_id)
        assert album.export_slug == "Mixed"
        convert_entries = [
            json.loads(a.data)
            for a in db.query(Activity).filter(Activity.action == "ingest")
            if json.loads(a.data)["stage"] == "convert"
        ]
        assert [e["runId"] for e in convert_entries] == [job.id]
    finally:
        db.close()
