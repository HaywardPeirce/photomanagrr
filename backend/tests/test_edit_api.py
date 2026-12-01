import time

from PIL import Image

from app.db.session import SessionLocal
from app.models import Job, LibraryRoot, Photo


def _make_photo(tmp_path):
    photo_path = tmp_path / "negative.jpg"
    Image.new("RGB", (8, 8), color=(180, 60, 60)).save(photo_path, format="JPEG")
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


def test_edit_photo_invert_end_to_end(client, tmp_path):
    photo_id = _make_photo(tmp_path)

    response = client.post(f"/api/photos/{photo_id}/edit", json={"ops": [{"op": "invert"}]})
    assert response.status_code == 200
    job = response.json()
    assert job["type"] == "edit_render"
    assert _wait_for_job_done(job["id"]) == "done"

    photo_detail = client.get(f"/api/photos/{photo_id}").json()
    assert photo_detail["current_derivative_id"] is not None

    derivatives = client.get(f"/api/photos/{photo_id}/derivatives").json()
    # Plus the thumbnail, which follows the edit.
    assert sorted(d["kind"] for d in derivatives) == ["edit_render", "thumbnail"]
    derivatives = [d for d in derivatives if d["kind"] == "edit_render"]
    assert '"invert"' in derivatives[0]["ops_json"]


def test_edit_photo_with_invalid_base_derivative_404s(client, tmp_path):
    photo_id = _make_photo(tmp_path)
    response = client.post(
        f"/api/photos/{photo_id}/edit",
        json={"base_derivative_id": 999999, "ops": [{"op": "invert"}]},
    )
    assert response.status_code == 404


def test_edit_chain_records_lineage_via_api(client, tmp_path):
    photo_id = _make_photo(tmp_path)

    first_job = client.post(f"/api/photos/{photo_id}/edit", json={"ops": [{"op": "invert"}]}).json()
    _wait_for_job_done(first_job["id"])
    first_derivative_id = client.get(f"/api/photos/{photo_id}").json()["current_derivative_id"]

    second_job = client.post(
        f"/api/photos/{photo_id}/edit",
        json={
            "base_derivative_id": first_derivative_id,
            "ops": [{"op": "brightness", "amount": 0.1}],
        },
    ).json()
    _wait_for_job_done(second_job["id"])

    derivatives = client.get(f"/api/photos/{photo_id}/derivatives").json()
    derivatives = [d for d in derivatives if d["kind"] == "edit_render"]
    assert len(derivatives) == 2
    by_id = {d["id"]: d for d in derivatives}
    second_derivative = next(d for d in derivatives if d["id"] != first_derivative_id)
    assert second_derivative["parent_derivative_id"] == first_derivative_id
    assert by_id[first_derivative_id]["is_current_viewable"] is False
    assert second_derivative["is_current_viewable"] is True


def test_preview_source_returns_cached_derivative(client, tmp_path):
    photo_id = _make_photo(tmp_path)

    first = client.get(f"/api/photos/{photo_id}/preview-source")
    assert first.status_code == 200
    assert first.json()["kind"] == "preview"

    second = client.get(f"/api/photos/{photo_id}/preview-source")
    assert second.json()["id"] == first.json()["id"]  # cached, not regenerated

    file_response = client.get(f"/api/derivatives/{first.json()['id']}/file")
    assert file_response.status_code == 200
    assert file_response.headers["content-type"] == "image/jpeg"


def test_preview_source_follows_the_current_edit(client, tmp_path):
    """The editor previews the version the next edit is applied to."""
    photo_id = _make_photo(tmp_path)
    original_preview = client.get(f"/api/photos/{photo_id}/preview-source").json()

    response = client.post(
        f"/api/photos/{photo_id}/edit", json={"ops": [{"op": "rotate", "degrees": 90}]}
    )
    assert _wait_for_job_done(response.json()["id"]) == "done"
    current_id = client.get(f"/api/photos/{photo_id}").json()["current_derivative_id"]

    edited_preview = client.get(f"/api/photos/{photo_id}/preview-source").json()
    assert edited_preview["kind"] == "preview"
    assert edited_preview["id"] != original_preview["id"]
    assert edited_preview["parent_derivative_id"] == current_id
    again = client.get(f"/api/photos/{photo_id}/preview-source").json()
    assert again["id"] == edited_preview["id"]  # cached per version


def test_edit_and_restore_replace_the_thumbnail(client, tmp_path):
    """The grid's thumbnail shows the photo as it currently looks."""
    photo_path = tmp_path / "wide.jpg"
    Image.new("RGB", (40, 20), color=(10, 120, 200)).save(photo_path, format="JPEG")
    db = SessionLocal()
    try:
        root = LibraryRoot(root_key="WIDE", label="Wide", container_path=str(tmp_path))
        db.add(root)
        db.commit()
        photo = Photo(
            library_root_id=root.id,
            relative_path="wide.jpg",
            file_hash="wide123",
            size_bytes=photo_path.stat().st_size,
            format="JPG",
        )
        db.add(photo)
        db.commit()
        photo_id = photo.id
    finally:
        db.close()

    def thumbnail():
        derivatives = client.get(f"/api/photos/{photo_id}/derivatives").json()
        thumbs = [d for d in derivatives if d["kind"] == "thumbnail"]
        assert len(thumbs) == 1
        return thumbs[0]

    response = client.post(
        f"/api/photos/{photo_id}/edit", json={"ops": [{"op": "rotate", "degrees": 90}]}
    )
    assert _wait_for_job_done(response.json()["id"]) == "done"
    rotated = thumbnail()
    assert (rotated["width"], rotated["height"]) == (20, 40)
    assert client.get(f"/api/photos/{photo_id}").json()["thumbnail_derivative_id"] == rotated["id"]

    # Restoring the original (no base, no ops) turns the thumbnail back.
    response = client.post(f"/api/photos/{photo_id}/edit", json={"ops": []})
    assert _wait_for_job_done(response.json()["id"]) == "done"
    restored = thumbnail()
    assert (restored["width"], restored["height"]) == (40, 20)
    assert restored["id"] != rotated["id"]
