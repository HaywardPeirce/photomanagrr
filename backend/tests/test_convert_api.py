import time

import numpy as np
import pytest
from PIL import Image

from app.db.session import SessionLocal
from app.models import Job, LibraryRoot, Photo
from app.services import image_service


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


def _wait_for_job_done(job_id, timeout=10):
    deadline = time.time() + timeout
    db = SessionLocal()
    try:
        while time.time() < deadline:
            db.expire_all()
            job = db.get(Job, job_id)
            if job.status in ("done", "failed"):
                return job.status
            time.sleep(0.1)
        return "timeout"
    finally:
        db.close()


def test_convert_single_photo_end_to_end(client, tmp_path):
    photo_id = _make_photo(tmp_path)

    response = client.post(
        f"/api/photos/{photo_id}/convert", json={"format": "JPEG", "quality": 80}
    )
    assert response.status_code == 200
    job = response.json()
    assert job["type"] == "convert"

    status = _wait_for_job_done(job["id"])
    assert status == "done"

    photo_response = client.get(f"/api/photos/{photo_id}")
    body = photo_response.json()
    assert body["current_derivative_id"] is not None
    assert body["thumbnail_derivative_id"] is not None

    file_response = client.get(f"/api/derivatives/{body['current_derivative_id']}/file")
    assert file_response.status_code == 200
    assert file_response.headers["content-type"] == "image/jpeg"


def test_convert_uses_app_settings_defaults_when_omitted(client, tmp_path):
    photo_id = _make_photo(tmp_path)

    response = client.post(f"/api/photos/{photo_id}/convert", json={})
    assert response.status_code == 200


def test_bulk_convert_skips_unknown_photo_ids(client, tmp_path):
    photo_id = _make_photo(tmp_path)

    response = client.post(
        "/api/photos/bulk/convert", json={"photo_ids": [photo_id, 999999], "format": "JPEG"}
    )
    assert response.status_code == 200
    jobs = response.json()
    assert len(jobs) == 1


def test_convert_rejects_unknown_format(client, tmp_path):
    # Regression: any format used to be accepted, encoded as AVIF and
    # recorded under the bogus name.
    photo_id = _make_photo(tmp_path)

    single = client.post(f"/api/photos/{photo_id}/convert", json={"format": "bogus"})
    bulk = client.post("/api/photos/bulk/convert", json={"photo_ids": [photo_id], "format": "PNG"})
    assert single.status_code == 422
    assert bulk.status_code == 422


def test_convert_format_is_case_insensitive(client, tmp_path):
    photo_id = _make_photo(tmp_path)

    response = client.post(f"/api/photos/{photo_id}/convert", json={"format": "avif"})
    assert response.status_code == 200
    assert _wait_for_job_done(response.json()["id"]) == "done"
    body = client.get(f"/api/photos/{photo_id}").json()
    file_response = client.get(f"/api/derivatives/{body['current_derivative_id']}/file")
    assert file_response.headers["content-type"] == "image/avif"


def test_image_service_rejects_unknown_format():
    with pytest.raises(ValueError, match="Unsupported output format"):
        image_service.encode_image(np.zeros((2, 2, 3), dtype=np.uint8), "BOGUS", 90)
    with pytest.raises(ValueError, match="Unsupported output format"):
        image_service.extension_for_format("BOGUS")


def test_derivative_file_404_for_unknown_id(client):
    response = client.get("/api/derivatives/999999/file")
    assert response.status_code == 404
