import time

from PIL import Image

from app.db.session import SessionLocal
from app.models import Job, LibraryRoot, Photo


def _make_photo(tmp_path, orientation=1):
    path = tmp_path / "family.jpg"
    im = Image.new("RGB", (60, 40), color=(120, 80, 40))
    exif = im.getexif()
    if orientation != 1:
        exif[274] = orientation
    im.save(path, format="JPEG", exif=exif)
    db = SessionLocal()
    try:
        root = LibraryRoot(root_key="FAM", label="Family", container_path=str(tmp_path))
        db.add(root)
        db.commit()
        photo = Photo(
            library_root_id=root.id,
            relative_path="family.jpg",
            file_hash="fam1",
            size_bytes=path.stat().st_size,
            format="JPG",
            exif_json=f'{{"Orientation": {orientation}}}',
        )
        db.add(photo)
        db.commit()
        return photo.id
    finally:
        db.close()


def _wait(job_id, timeout=10):
    deadline = time.time() + timeout
    db = SessionLocal()
    try:
        while time.time() < deadline:
            db.expire_all()
            status = db.get(Job, job_id).status
            if status in ("done", "failed"):
                return status
            time.sleep(0.1)
        return "timeout"
    finally:
        db.close()


def _box(client, photo_id, person_id):
    person = next(
        p for p in client.get(f"/api/photos/{photo_id}").json()["people"] if p["id"] == person_id
    )
    if person["region_x"] is None:
        return None
    return tuple(round(person[k], 4) for k in ("region_x", "region_y", "region_w", "region_h"))


def _edit(client, photo_id, ops, base=None):
    body = {"ops": ops}
    if base is not None:
        body["base_derivative_id"] = base
    assert _wait(client.post(f"/api/photos/{photo_id}/edit", json=body).json()["id"]) == "done"
    return client.get(f"/api/photos/{photo_id}").json()["current_derivative_id"]


def test_face_box_follows_rotate_crop_and_restore(client, tmp_path):
    photo_id = _make_photo(tmp_path)
    assert _wait(client.post(f"/api/photos/{photo_id}/convert", json={}).json()["id"]) == "done"
    converted = client.get(f"/api/photos/{photo_id}").json()["current_derivative_id"]
    person_id = client.post("/api/people", json={"name": "Ada"}).json()["id"]
    client.post(
        f"/api/photos/{photo_id}/people/{person_id}", json={"x": 0.1, "y": 0.2, "w": 0.2, "h": 0.3}
    )
    assert _box(client, photo_id, person_id) == (0.1, 0.2, 0.2, 0.3)

    # Rotated a quarter turn clockwise: the box turns with the photo.
    rotated = _edit(client, photo_id, [{"op": "rotate", "degrees": 90}], base=converted)
    assert _box(client, photo_id, person_id) == (0.5, 0.1, 0.3, 0.2)

    # Cropped to the right half of the rotated photo: the box is cut away.
    _edit(client, photo_id, [{"op": "crop", "x": 0.0, "y": 0.5, "w": 1.0, "h": 0.5}], base=rotated)
    assert _box(client, photo_id, person_id) is None
    assert client.get(f"/api/people/{person_id}").json()["profile_picture_url"] is None

    # Restoring the first conversion brings it back where it was drawn.
    _edit(client, photo_id, [], base=converted)
    assert _box(client, photo_id, person_id) == (0.1, 0.2, 0.2, 0.3)
    assert client.get(f"/api/people/{person_id}").json()["profile_picture_url"] is not None


def test_portrait_camera_photo_converts_upright(client, tmp_path):
    photo_id = _make_photo(tmp_path, orientation=6)
    assert _wait(client.post(f"/api/photos/{photo_id}/convert", json={}).json()["id"]) == "done"
    derivatives = client.get(f"/api/photos/{photo_id}/derivatives").json()
    version = next(d for d in derivatives if d["is_current_viewable"])
    assert (version["width"], version["height"]) == (40, 60)
    thumbnail = next(d for d in derivatives if d["kind"] == "thumbnail")
    assert thumbnail["height"] > thumbnail["width"]
