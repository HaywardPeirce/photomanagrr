import time

from PIL import Image

from app.db.session import SessionLocal
from app.models import Job, LibraryRoot, Photo


def _make_photo(tmp_path, name="photo.jpg"):
    photo_path = tmp_path / name
    Image.new("RGB", (4, 4), color=(10, 20, 30)).save(photo_path, format="JPEG")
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
        )
        db.add(photo)
        db.commit()
        db.refresh(photo)
        return photo.id
    finally:
        db.close()


def _wait_for_jobs_done(job_ids, timeout=10):
    deadline = time.time() + timeout
    db = SessionLocal()
    try:
        while time.time() < deadline:
            db.expire_all()
            jobs = db.query(Job).filter(Job.id.in_(job_ids)).all()
            if all(j.status in ("done", "failed") for j in jobs) and len(jobs) == len(job_ids):
                return [j.status for j in jobs]
            time.sleep(0.1)
        return ["timeout"]
    finally:
        db.close()


def test_create_and_list_tool_only_album(client):
    response = client.post("/api/albums", json={"name": "Summer Trip", "mode": "tool_only"})
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "tool_only"
    assert body["export_slug"] is None
    assert body["photo_count"] == 0

    list_response = client.get("/api/albums")
    assert list_response.status_code == 200
    assert len(list_response.json()) == 1


def test_create_plex_visible_album_gets_export_slug(client):
    response = client.post("/api/albums", json={"name": "Grandma's House", "mode": "plex_visible"})
    assert response.status_code == 200
    body = response.json()
    # Plex shows the folder name as the album name, so it's the album's name.
    assert body["export_slug"] == "Grandma's House"


def test_add_photos_to_tool_only_album(client, tmp_path):
    photo_id = _make_photo(tmp_path)
    album_id = client.post("/api/albums", json={"name": "Album", "mode": "tool_only"}).json()["id"]

    response = client.post(f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [photo_id]})
    assert response.status_code == 200
    assert response.json()["added"] == 1

    photos_response = client.get(f"/api/albums/{album_id}/photos")
    assert photos_response.json()["total"] == 1

    album_response = client.get(f"/api/albums/{album_id}")
    assert album_response.json()["photo_count"] == 1


def test_add_photos_to_tool_only_album_does_not_create_symlinks(client, tmp_path):
    photo_id = _make_photo(tmp_path)
    album_id = client.post("/api/albums", json={"name": "Album", "mode": "tool_only"}).json()["id"]

    client.post(f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [photo_id]})

    # No album_export job should have been enqueued for a tool-only album.
    jobs = client.get("/api/jobs", params={"job_type": "album_export"}).json()
    assert jobs == []


def test_add_photos_to_plex_visible_album_creates_symlinks(client, tmp_path):
    photo_id = _make_photo(tmp_path)
    album_id = client.post("/api/albums", json={"name": "Album", "mode": "plex_visible"}).json()[
        "id"
    ]

    response = client.post(f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [photo_id]})
    assert response.status_code == 200

    jobs = client.get("/api/jobs", params={"job_type": "album_export"}).json()
    assert len(jobs) == 1
    statuses = _wait_for_jobs_done([j["id"] for j in jobs])
    assert statuses == ["done"]

    photo_detail = client.get(f"/api/photos/{photo_id}").json()
    assert photo_detail["current_derivative_id"] is not None


def test_remove_photo_from_plex_visible_album(client, tmp_path):
    photo_id = _make_photo(tmp_path)
    album_id = client.post("/api/albums", json={"name": "Album", "mode": "plex_visible"}).json()[
        "id"
    ]
    client.post(f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [photo_id]})

    jobs = client.get("/api/jobs", params={"job_type": "album_export"}).json()
    _wait_for_jobs_done([j["id"] for j in jobs])

    remove_response = client.post(
        f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [photo_id], "remove": True}
    )
    assert remove_response.status_code == 200
    assert remove_response.json()["removed"] == 1

    photos_response = client.get(f"/api/albums/{album_id}/photos")
    assert photos_response.json()["total"] == 0


def test_toggle_mode_to_plex_visible_exports_existing_photos(client, tmp_path):
    photo_id = _make_photo(tmp_path)
    album_id = client.post("/api/albums", json={"name": "Album", "mode": "tool_only"}).json()["id"]
    client.post(f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [photo_id]})

    response = client.post(f"/api/albums/{album_id}/mode", json={"mode": "plex_visible"})
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "plex_visible"
    assert body["export_slug"] is not None

    jobs = client.get("/api/jobs", params={"job_type": "album_export"}).json()
    statuses = _wait_for_jobs_done([j["id"] for j in jobs])
    assert statuses == ["done"]


def test_toggle_mode_back_to_tool_only_removes_export_folder(client, tmp_path):
    photo_id = _make_photo(tmp_path)
    album_id = client.post("/api/albums", json={"name": "Album", "mode": "plex_visible"}).json()[
        "id"
    ]
    client.post(f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [photo_id]})
    jobs = client.get("/api/jobs", params={"job_type": "album_export"}).json()
    _wait_for_jobs_done([j["id"] for j in jobs])

    photo_detail = client.get(f"/api/photos/{photo_id}").json()
    assert photo_detail["current_derivative_id"] is not None

    response = client.post(f"/api/albums/{album_id}/mode", json={"mode": "tool_only"})
    assert response.status_code == 200
    assert response.json()["mode"] == "tool_only"

    all_jobs = client.get("/api/jobs", params={"job_type": "album_export"}).json()
    statuses = _wait_for_jobs_done([j["id"] for j in all_jobs])
    assert all(s == "done" for s in statuses)

    # Membership survives the mode toggle -- only the on-disk export changes.
    photos_response = client.get(f"/api/albums/{album_id}/photos")
    assert photos_response.json()["total"] == 1


def test_rename_plex_album_renames_its_folder(client):
    album_id = client.post("/api/albums", json={"name": "Original", "mode": "plex_visible"}).json()[
        "id"
    ]

    response = client.patch(f"/api/albums/{album_id}", json={"name": "Renamed"})
    assert response.status_code == 200
    assert response.json()["name"] == "Renamed"
    assert response.json()["export_slug"] == "Renamed"


def test_turning_plex_off_frees_the_folder_name(client):
    album_id = client.post("/api/albums", json={"name": "Trips", "mode": "plex_visible"}).json()[
        "id"
    ]
    client.post(f"/api/albums/{album_id}/mode", json={"mode": "tool_only"})
    for _ in range(50):
        if client.get(f"/api/albums/{album_id}").json()["export_slug"] is None:
            break
        time.sleep(0.1)
    other = client.post("/api/albums", json={"name": "Trips", "mode": "plex_visible"}).json()
    assert other["export_slug"] == "Trips"


def test_delete_tool_only_album(client):
    album_id = client.post("/api/albums", json={"name": "Temp", "mode": "tool_only"}).json()["id"]
    response = client.delete(f"/api/albums/{album_id}")
    assert response.status_code == 200
    assert client.get(f"/api/albums/{album_id}").status_code == 404


def test_get_album_404(client):
    assert client.get("/api/albums/999999").status_code == 404


def test_create_album_invalid_mode_rejected(client):
    response = client.post("/api/albums", json={"name": "Bad", "mode": "not-a-mode"})
    assert response.status_code == 400


def test_list_photo_albums(client, tmp_path):
    photo_id = _make_photo(tmp_path)
    album_a = client.post("/api/albums", json={"name": "A", "mode": "tool_only"}).json()["id"]
    album_b = client.post("/api/albums", json={"name": "B", "mode": "tool_only"}).json()["id"]
    client.post("/api/albums", json={"name": "C (not a member)", "mode": "tool_only"})

    client.post(f"/api/albums/{album_a}/photos/bulk", json={"photo_ids": [photo_id]})
    client.post(f"/api/albums/{album_b}/photos/bulk", json={"photo_ids": [photo_id]})

    response = client.get(f"/api/photos/{photo_id}/albums")
    assert response.status_code == 200
    names = {a["name"] for a in response.json()}
    assert names == {"A", "B"}
