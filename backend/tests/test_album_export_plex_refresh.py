import time

from PIL import Image

from app.db.session import SessionLocal
from app.models import Job, LibraryRoot, Photo
from app.services import plex_service


def _make_photo(tmp_path):
    photo_path = tmp_path / "photo.jpg"
    Image.new("RGB", (4, 4), color=(10, 20, 30)).save(photo_path, format="JPEG")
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


def _wait_for_jobs_done(job_ids, timeout=10):
    deadline = time.time() + timeout
    db = SessionLocal()
    try:
        while time.time() < deadline:
            db.expire_all()
            jobs = db.query(Job).filter(Job.id.in_(job_ids)).all()
            if len(jobs) == len(job_ids) and all(j.status in ("done", "failed") for j in jobs):
                return jobs
            time.sleep(0.1)
        return None
    finally:
        db.close()


def test_album_export_triggers_plex_refresh_when_enabled(client, tmp_path, monkeypatch):
    photo_id = _make_photo(tmp_path)

    client.patch(
        "/api/settings/plex",
        json={
            "plex_base_url": "http://plex.local:32400",
            "plex_token": "tok",
            "plex_section_id": "2",
            "plex_auto_refresh": True,
        },
    )

    calls = []
    monkeypatch.setattr(
        plex_service,
        "refresh_section",
        lambda base_url, token, section_id: calls.append((base_url, token, section_id)) or True,
    )

    album_id = client.post("/api/albums", json={"name": "Album", "mode": "plex_visible"}).json()[
        "id"
    ]
    client.post(f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [photo_id]})

    jobs = client.get("/api/jobs", params={"job_type": "album_export"}).json()
    _wait_for_jobs_done([j["id"] for j in jobs])

    assert calls == [("http://plex.local:32400", "tok", "2")]


def test_album_export_skips_plex_refresh_when_disabled(client, tmp_path, monkeypatch):
    photo_id = _make_photo(tmp_path)

    client.patch(
        "/api/settings/plex",
        json={
            "plex_base_url": "http://plex.local:32400",
            "plex_token": "tok",
            "plex_section_id": "2",
            "plex_auto_refresh": False,
        },
    )

    calls = []
    monkeypatch.setattr(
        plex_service,
        "refresh_section",
        lambda base_url, token, section_id: calls.append(1) or True,
    )

    album_id = client.post("/api/albums", json={"name": "Album", "mode": "plex_visible"}).json()[
        "id"
    ]
    client.post(f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [photo_id]})

    jobs = client.get("/api/jobs", params={"job_type": "album_export"}).json()
    _wait_for_jobs_done([j["id"] for j in jobs])

    assert calls == []


def test_album_export_skips_refresh_when_not_fully_configured(client, tmp_path, monkeypatch):
    photo_id = _make_photo(tmp_path)

    # auto_refresh on, but no token/section configured.
    client.patch("/api/settings/plex", json={"plex_auto_refresh": True})

    calls = []
    monkeypatch.setattr(
        plex_service,
        "refresh_section",
        lambda base_url, token, section_id: calls.append(1) or True,
    )

    album_id = client.post("/api/albums", json={"name": "Album", "mode": "plex_visible"}).json()[
        "id"
    ]
    client.post(f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [photo_id]})

    jobs = client.get("/api/jobs", params={"job_type": "album_export"}).json()
    result_jobs = _wait_for_jobs_done([j["id"] for j in jobs])

    assert calls == []
    assert all(j.status == "done" for j in result_jobs)
