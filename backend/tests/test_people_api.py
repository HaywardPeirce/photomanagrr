import io

from PIL import Image

from app.db.session import SessionLocal
from app.models import LibraryRoot, Photo


def _make_photos(tmp_path, count):
    db = SessionLocal()
    try:
        root = LibraryRoot(root_key="FACES", label="Faces", container_path=str(tmp_path))
        db.add(root)
        db.commit()
        ids = []
        for i in range(count):
            path = tmp_path / f"face{i}.jpg"
            Image.new("RGB", (80, 60), color=(40 * i, 90, 160)).save(path, format="JPEG")
            photo = Photo(
                library_root_id=root.id,
                relative_path=path.name,
                file_hash=f"face{i}",
                size_bytes=path.stat().st_size,
                format="JPG",
            )
            db.add(photo)
            db.commit()
            ids.append(photo.id)
        return ids
    finally:
        db.close()


def _box(x=0.25, y=0.25):
    return {"x": x, "y": y, "w": 0.3, "h": 0.4}


def test_first_face_box_is_the_default_profile_picture(client, tmp_path):
    first, second = _make_photos(tmp_path, 2)
    person = client.post("/api/people", json={"name": "Ada"}).json()
    assert person["profile_picture_url"] is None

    # Tagged without a box: still no picture.
    client.post(f"/api/photos/{second}/people/{person['id']}")
    assert client.get(f"/api/people/{person['id']}").json()["profile_picture_url"] is None

    client.post(f"/api/photos/{second}/people/{person['id']}", json=_box())
    client.post(f"/api/photos/{first}/people/{person['id']}", json=_box())
    detail = client.get(f"/api/people/{person['id']}").json()
    # The box on `second` was drawn first, even though `first` has the lower id.
    assert [f["photo_id"] for f in detail["faces"]] == [second, first]
    assert detail["profile_photo_id"] is None
    assert f"/faces/{second}/image" in detail["profile_picture_url"]

    image = client.get(detail["profile_picture_url"])
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/jpeg"
    assert "immutable" in image.headers["cache-control"]
    assert Image.open(io.BytesIO(image.content)).size == (256, 256)


def test_picked_profile_picture_wins_and_can_be_reset(client, tmp_path):
    first, second = _make_photos(tmp_path, 2)
    person_id = client.post("/api/people", json={"name": "Grace"}).json()["id"]
    client.post(f"/api/photos/{first}/people/{person_id}", json=_box())
    client.post(f"/api/photos/{second}/people/{person_id}", json=_box(0.5, 0.4))

    picked = client.patch(f"/api/people/{person_id}", json={"profile_photo_id": second}).json()
    assert f"/faces/{second}/image" in picked["profile_picture_url"]
    listed = next(p for p in client.get("/api/people").json() if p["id"] == person_id)
    assert listed["profile_picture_url"] == picked["profile_picture_url"]

    # Moving the box changes the URL, so a cached image isn't reused.
    client.post(f"/api/photos/{second}/people/{person_id}", json=_box(0.1, 0.1))
    moved = client.get(f"/api/people/{person_id}").json()["profile_picture_url"]
    assert moved != picked["profile_picture_url"]

    # Clearing the picked photo's box falls back to the first one drawn.
    client.delete(f"/api/photos/{second}/people/{person_id}/region")
    assert (
        f"/faces/{first}/image"
        in client.get(f"/api/people/{person_id}").json()["profile_picture_url"]
    )

    reset = client.patch(f"/api/people/{person_id}", json={"profile_photo_id": None}).json()
    assert f"/faces/{first}/image" in reset["profile_picture_url"]


def test_profile_picture_must_be_a_face_box(client, tmp_path):
    (photo,) = _make_photos(tmp_path, 1)
    person_id = client.post("/api/people", json={"name": "Alan"}).json()["id"]
    client.post(f"/api/photos/{photo}/people/{person_id}")  # tagged, no box
    response = client.patch(f"/api/people/{person_id}", json={"profile_photo_id": photo})
    assert response.status_code == 400
    assert client.get(f"/api/people/{person_id}/faces/{photo}/image").status_code == 404


def test_people_graph_links_people_in_the_same_photos(client, tmp_path):
    first, second, third = _make_photos(tmp_path, 3)
    ada, bob, cy = (
        client.post("/api/people", json={"name": name}).json()["id"]
        for name in ("Ada", "Bob", "Cy")
    )
    for photo in (first, second):
        client.post(f"/api/photos/{photo}/people/{ada}")
        client.post(f"/api/photos/{photo}/people/{bob}")
    client.post(f"/api/photos/{third}/people/{cy}")

    graph = client.get("/api/people/graph").json()
    counts = {p["id"]: p["photo_count"] for p in graph["people"]}
    assert counts[ada] == 2 and counts[cy] == 1
    assert graph["links"] == [{"source": ada, "target": bob, "photo_count": 2}]

    # "Together" narrows the person filter to photos with all of them.
    either = client.get(f"/api/photos?person={ada}&person={cy}").json()
    assert either["total"] == 3
    both = client.get(f"/api/photos?person={ada}&person={bob}&together=true").json()
    assert both["total"] == 2
    none = client.get(f"/api/photos?person={ada}&person={cy}&together=true").json()
    assert none["total"] == 0
