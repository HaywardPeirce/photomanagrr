from app.db.session import SessionLocal
from app.models import LibraryRoot, Photo


def _make_photo(relative_path="photo.jpg"):
    db = SessionLocal()
    try:
        root = db.query(LibraryRoot).first()
        if root is None:
            root = LibraryRoot(root_key="TEST", label="Test", container_path="/tmp/does-not-matter")
            db.add(root)
            db.commit()
            db.refresh(root)
        photo = Photo(
            library_root_id=root.id,
            relative_path=relative_path,
            file_hash=relative_path,
            size_bytes=100,
            format="JPG",
        )
        db.add(photo)
        db.commit()
        db.refresh(photo)
        return photo.id
    finally:
        db.close()


def test_get_person_detail_includes_photo_count_and_albums(client):
    photo_id = _make_photo()
    person_id = client.post("/api/people", json={"name": "Mom"}).json()["id"]
    client.post(f"/api/photos/{photo_id}/people/{person_id}")
    album_id = client.post("/api/albums", json={"name": "Vacation", "mode": "tool_only"}).json()[
        "id"
    ]
    client.post(f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [photo_id]})

    response = client.get(f"/api/people/{person_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["photo_count"] == 1
    assert [a["name"] for a in body["albums"]] == ["Vacation"]


def test_get_person_detail_404(client):
    response = client.get("/api/people/999999")
    assert response.status_code == 404


def test_rename_person(client):
    person_id = client.post("/api/people", json={"name": "Mom"}).json()["id"]
    response = client.patch(f"/api/people/{person_id}", json={"name": "Jane"})
    assert response.status_code == 200
    assert response.json()["name"] == "Jane"


def test_merge_person_moves_photo_tags_and_hides_source(client):
    photo_id = _make_photo()
    mom_id = client.post("/api/people", json={"name": "Mom"}).json()["id"]
    jane_id = client.post("/api/people", json={"name": "Jane"}).json()["id"]
    client.post(f"/api/photos/{photo_id}/people/{mom_id}")

    response = client.post(f"/api/people/{mom_id}/merge", json={"target_person_id": jane_id})
    assert response.status_code == 200
    assert response.json()["id"] == jane_id

    detail = client.get(f"/api/photos/{photo_id}").json()
    assert [p["name"] for p in detail["people"]] == ["Jane"]

    people_list = client.get("/api/people").json()
    assert "Mom" not in [p["name"] for p in people_list]


def test_merge_person_transfers_region_when_target_has_none(client):
    photo_id = _make_photo()
    mom_id = client.post("/api/people", json={"name": "Mom"}).json()["id"]
    jane_id = client.post("/api/people", json={"name": "Jane"}).json()["id"]
    client.post(
        f"/api/photos/{photo_id}/people/{mom_id}",
        json={"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4},
    )

    response = client.post(f"/api/people/{mom_id}/merge", json={"target_person_id": jane_id})
    assert response.status_code == 200

    detail = client.get(f"/api/photos/{photo_id}").json()
    assert len(detail["people"]) == 1
    person = detail["people"][0]
    assert person["name"] == "Jane"
    assert person["region_x"] == 0.1
    assert person["region_y"] == 0.2


def test_merge_person_keeps_target_region_on_conflict(client):
    photo_id = _make_photo()
    mom_id = client.post("/api/people", json={"name": "Mom"}).json()["id"]
    jane_id = client.post("/api/people", json={"name": "Jane"}).json()["id"]
    client.post(
        f"/api/photos/{photo_id}/people/{mom_id}",
        json={"x": 0.1, "y": 0.1, "w": 0.1, "h": 0.1},
    )
    client.post(
        f"/api/photos/{photo_id}/people/{jane_id}",
        json={"x": 0.9, "y": 0.9, "w": 0.05, "h": 0.05},
    )

    response = client.post(f"/api/people/{mom_id}/merge", json={"target_person_id": jane_id})
    assert response.status_code == 200

    detail = client.get(f"/api/photos/{photo_id}").json()
    assert len(detail["people"]) == 1  # both pairings collapsed into one
    person = detail["people"][0]
    assert person["name"] == "Jane"
    assert person["region_x"] == 0.9  # target's own region wins, not source's


def test_merge_person_into_self_rejected(client):
    person_id = client.post("/api/people", json={"name": "Solo"}).json()["id"]
    response = client.post(f"/api/people/{person_id}/merge", json={"target_person_id": person_id})
    assert response.status_code == 400


def test_merge_unknown_person_404s(client):
    person_id = client.post("/api/people", json={"name": "Real"}).json()["id"]
    response = client.post(f"/api/people/{person_id}/merge", json={"target_person_id": 999999})
    assert response.status_code == 404
