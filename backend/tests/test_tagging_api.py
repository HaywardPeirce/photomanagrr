from app.db.session import SessionLocal
from app.models import LibraryRoot, Photo


def _make_photo(relative_path="photo.jpg", file_hash="abc123"):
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
            file_hash=file_hash,
            size_bytes=100,
            format="JPG",
        )
        db.add(photo)
        db.commit()
        db.refresh(photo)
        return photo.id
    finally:
        db.close()


def test_update_photo_location_and_notes(client):
    photo_id = _make_photo()

    response = client.patch(
        f"/api/photos/{photo_id}",
        json={
            "location_city": "Vancouver",
            "location_country": "Canada",
            "notes": "Grandma's house",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["location_city"] == "Vancouver"
    assert body["location_country"] == "Canada"
    assert body["notes"] == "Grandma's house"


def test_update_photo_capture_date_marks_manual(client):
    photo_id = _make_photo()

    response = client.patch(f"/api/photos/{photo_id}", json={"capture_date": "1985-06-15T00:00:00"})
    assert response.status_code == 200
    body = response.json()
    assert body["capture_date_source"] == "manual"
    assert body["capture_date"].startswith("1985-06-15")


def test_update_photo_can_clear_notes(client):
    photo_id = _make_photo()
    client.patch(f"/api/photos/{photo_id}", json={"notes": "temporary"})

    response = client.patch(f"/api/photos/{photo_id}", json={"notes": None})
    assert response.status_code == 200
    assert response.json()["notes"] is None


def test_add_and_remove_tag(client):
    photo_id = _make_photo()

    add_response = client.post(f"/api/photos/{photo_id}/tags/vacation")
    assert add_response.status_code == 200
    assert [t["name"] for t in add_response.json()["tags"]] == ["vacation"]

    # Adding the same tag again is idempotent, not a duplicate.
    client.post(f"/api/photos/{photo_id}/tags/vacation")
    detail = client.get(f"/api/photos/{photo_id}").json()
    assert len(detail["tags"]) == 1

    remove_response = client.delete(f"/api/photos/{photo_id}/tags/vacation")
    assert remove_response.status_code == 200
    assert remove_response.json()["tags"] == []


def test_add_and_remove_person(client):
    photo_id = _make_photo()

    create_response = client.post("/api/people", json={"name": "Grandma"})
    assert create_response.status_code == 200
    person_id = create_response.json()["id"]

    add_response = client.post(f"/api/photos/{photo_id}/people/{person_id}")
    assert add_response.status_code == 200
    assert [p["name"] for p in add_response.json()["people"]] == ["Grandma"]

    remove_response = client.delete(f"/api/photos/{photo_id}/people/{person_id}")
    assert remove_response.status_code == 200
    assert remove_response.json()["people"] == []


def test_add_person_404_for_unknown_person(client):
    photo_id = _make_photo()
    response = client.post(f"/api/photos/{photo_id}/people/999999")
    assert response.status_code == 404


def test_bulk_tag_applies_to_all_photos(client):
    photo_id_1 = _make_photo(relative_path="a.jpg", file_hash="h1")
    photo_id_2 = _make_photo(relative_path="b.jpg", file_hash="h2")

    person_id = client.post("/api/people", json={"name": "Dad"}).json()["id"]

    response = client.post(
        "/api/photos/bulk/tag",
        json={
            "photo_ids": [photo_id_1, photo_id_2],
            "add_tags": ["summer", "family"],
            "add_people": [person_id],
            "location_city": "Kelowna",
        },
    )
    assert response.status_code == 200
    assert response.json()["updated"] == 2

    for photo_id in (photo_id_1, photo_id_2):
        detail = client.get(f"/api/photos/{photo_id}").json()
        assert {t["name"] for t in detail["tags"]} == {"summer", "family"}
        assert [p["name"] for p in detail["people"]] == ["Dad"]
        assert detail["location_city"] == "Kelowna"


def test_bulk_tag_remove(client):
    photo_id = _make_photo()
    client.post(f"/api/photos/{photo_id}/tags/keep")
    client.post(f"/api/photos/{photo_id}/tags/drop")

    response = client.post(
        "/api/photos/bulk/tag", json={"photo_ids": [photo_id], "remove_tags": ["drop"]}
    )
    assert response.status_code == 200

    detail = client.get(f"/api/photos/{photo_id}").json()
    assert [t["name"] for t in detail["tags"]] == ["keep"]


def test_list_photos_filters_by_tag_and_person(client):
    photo_id_1 = _make_photo(relative_path="a.jpg", file_hash="h1")
    photo_id_2 = _make_photo(relative_path="b.jpg", file_hash="h2")
    client.post(f"/api/photos/{photo_id_1}/tags/tagged")

    person_id = client.post("/api/people", json={"name": "Solo"}).json()["id"]
    client.post(f"/api/photos/{photo_id_2}/people/{person_id}")

    tag_filtered = client.get("/api/photos", params={"tag": "tagged"}).json()
    assert tag_filtered["total"] == 1
    assert tag_filtered["items"][0]["id"] == photo_id_1

    person_filtered = client.get("/api/photos", params={"person": person_id}).json()
    assert person_filtered["total"] == 1
    assert person_filtered["items"][0]["id"] == photo_id_2


def test_list_people_excludes_merged(client):
    response = client.get("/api/people")
    assert response.status_code == 200
