from app.db.session import SessionLocal
from app.models import LibraryRoot, Photo


def _make_photo(**overrides):
    db = SessionLocal()
    try:
        root = db.query(LibraryRoot).first()
        if root is None:
            root = LibraryRoot(root_key="TEST", label="Test", container_path="/tmp/does-not-matter")
            db.add(root)
            db.commit()
            db.refresh(root)
        defaults = {
            "library_root_id": root.id,
            "relative_path": "a.jpg",
            "file_hash": "abc123",
            "size_bytes": 100,
            "format": "JPG",
        }
        defaults.update(overrides)
        photo = Photo(**defaults)
        db.add(photo)
        db.commit()
        db.refresh(photo)
        return photo.id
    finally:
        db.close()


def test_list_photos_shows_missing_originals_but_not_ignored_files(client):
    _make_photo(relative_path="visible.jpg", is_missing=False)
    _make_photo(relative_path="gone.jpg", is_missing=True)
    _make_photo(relative_path="._junk.jpg", is_missing=True, processing_status="ignored")

    body = client.get("/api/photos", params={"sort": "name"}).json()
    by_path = {item["relative_path"]: item for item in body["items"]}
    assert set(by_path) == {"visible.jpg", "gone.jpg"}
    assert by_path["gone.jpg"]["is_missing"] is True

    response = client.get("/api/photos", params={"include_missing": False})
    assert [i["relative_path"] for i in response.json()["items"]] == ["visible.jpg"]


def test_list_photos_search_filters_by_path(client):
    _make_photo(relative_path="vacation/beach.jpg")
    _make_photo(relative_path="vacation/mountains.jpg")
    _make_photo(relative_path="home/kitchen.jpg", file_hash="def456")

    response = client.get("/api/photos", params={"q": "vacation"})
    assert response.json()["total"] == 2


def test_get_photo_detail(client):
    photo_id = _make_photo(relative_path="detail.jpg")

    response = client.get(f"/api/photos/{photo_id}")
    assert response.status_code == 200
    assert response.json()["relative_path"] == "detail.jpg"


def test_get_photo_detail_404(client):
    response = client.get("/api/photos/999999")
    assert response.status_code == 404


def test_list_photos_filters_by_multiple_people(client):
    alice_id = _make_photo(relative_path="alice.jpg")
    bob_id = _make_photo(relative_path="bob.jpg")
    _make_photo(relative_path="neither.jpg", file_hash="neither")

    alice = client.post("/api/people", json={"name": "Alice"}).json()["id"]
    bob = client.post("/api/people", json={"name": "Bob"}).json()["id"]
    client.post(f"/api/photos/{alice_id}/people/{alice}")
    client.post(f"/api/photos/{bob_id}/people/{bob}")

    response = client.get("/api/photos", params=[("person", alice), ("person", bob)])
    assert response.status_code == 200
    paths = {p["relative_path"] for p in response.json()["items"]}
    assert paths == {"alice.jpg", "bob.jpg"}


def test_add_person_to_photo_with_region_tags_and_sets_region_in_one_call(client):
    photo_id = _make_photo()
    person_id = client.post("/api/people", json={"name": "Alice"}).json()["id"]

    response = client.post(
        f"/api/photos/{photo_id}/people/{person_id}",
        json={"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4},
    )
    assert response.status_code == 200
    people = response.json()["people"]
    assert len(people) == 1
    assert people[0]["id"] == person_id
    assert people[0]["region_x"] == 0.1
    assert people[0]["region_y"] == 0.2
    assert people[0]["region_w"] == 0.3
    assert people[0]["region_h"] == 0.4


def test_tag_person_then_set_region_separately(client):
    photo_id = _make_photo()
    person_id = client.post("/api/people", json={"name": "Alice"}).json()["id"]

    client.post(f"/api/photos/{photo_id}/people/{person_id}")
    detail = client.get(f"/api/photos/{photo_id}").json()
    assert detail["people"][0]["region_x"] is None

    response = client.post(
        f"/api/photos/{photo_id}/people/{person_id}",
        json={"x": 0.5, "y": 0.5, "w": 0.1, "h": 0.1},
    )
    assert response.json()["people"][0]["region_x"] == 0.5


def test_clear_person_region_keeps_tag(client):
    photo_id = _make_photo()
    person_id = client.post("/api/people", json={"name": "Alice"}).json()["id"]
    client.post(
        f"/api/photos/{photo_id}/people/{person_id}",
        json={"x": 0.1, "y": 0.1, "w": 0.1, "h": 0.1},
    )

    response = client.delete(f"/api/photos/{photo_id}/people/{person_id}/region")
    assert response.status_code == 200
    people = response.json()["people"]
    assert len(people) == 1  # still tagged
    assert people[0]["region_x"] is None


def test_clear_region_404_when_not_tagged(client):
    photo_id = _make_photo()
    person_id = client.post("/api/people", json={"name": "Alice"}).json()["id"]
    response = client.delete(f"/api/photos/{photo_id}/people/{person_id}/region")
    assert response.status_code == 404


def test_untag_then_retag_does_not_leak_stale_region(client):
    photo_id = _make_photo()
    person_id = client.post("/api/people", json={"name": "Alice"}).json()["id"]
    client.post(
        f"/api/photos/{photo_id}/people/{person_id}",
        json={"x": 0.1, "y": 0.1, "w": 0.1, "h": 0.1},
    )

    remove_response = client.delete(f"/api/photos/{photo_id}/people/{person_id}")
    assert remove_response.json()["people"] == []

    retag_response = client.post(f"/api/photos/{photo_id}/people/{person_id}")
    assert retag_response.json()["people"][0]["region_x"] is None


def test_list_photos_filters_by_location(client):
    _make_photo(relative_path="paris.jpg", location_city="Paris")
    _make_photo(relative_path="rome.jpg", location_city="Rome", file_hash="rome")

    response = client.get("/api/photos", params={"location": "par"})
    assert response.status_code == 200
    paths = [p["relative_path"] for p in response.json()["items"]]
    assert paths == ["paris.jpg"]


def test_list_photos_sort_date_asc(client):
    from datetime import datetime

    _make_photo(relative_path="later.jpg", capture_date=datetime(2020, 1, 2))
    _make_photo(relative_path="earlier.jpg", capture_date=datetime(2020, 1, 1), file_hash="e")

    response = client.get("/api/photos", params={"sort": "date_asc"})
    assert response.status_code == 200
    paths = [p["relative_path"] for p in response.json()["items"]]
    assert paths == ["earlier.jpg", "later.jpg"]
