import os
import time

from PIL import Image

from app.config import get_settings
from app.db.session import SessionLocal
from app.models import (
    Album,
    AlbumFolder,
    AlbumPhoto,
    FolderAlbumRule,
    Job,
    LibraryRoot,
    Photo,
)
from app.services import album_export_service, album_tree_service, folder_album_service


def _root(db, tmp_path) -> LibraryRoot:
    root = db.query(LibraryRoot).filter(LibraryRoot.root_key == "TEST").first()
    if root is None:
        root = LibraryRoot(root_key="TEST", label="Archive", container_path=str(tmp_path))
        db.add(root)
        db.commit()
    return root


def _photo(db, tmp_path, relative_path: str) -> Photo:
    """A real JPEG on disk (Plex export converts it) plus its photos row."""
    abs_path = tmp_path / relative_path
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (4, 4), color=(10, 20, 30)).save(abs_path, format="JPEG")
    photo = Photo(
        library_root_id=_root(db, tmp_path).id,
        relative_path=relative_path,
        file_hash=relative_path,
        size_bytes=abs_path.stat().st_size,
        format="JPG",
    )
    db.add(photo)
    db.commit()
    return photo


def _rule(db, tmp_path, folder_path="", plex_visible=False) -> FolderAlbumRule:
    rule = FolderAlbumRule(
        library_root_id=_root(db, tmp_path).id, folder_path=folder_path, plex_visible=plex_visible
    )
    db.add(rule)
    db.commit()
    return rule


def _album(db, name: str) -> Album:
    return db.query(Album).filter(Album.name == name).one()


def _photo_paths(db, album: Album) -> list[str]:
    rows = (
        db.query(Photo.relative_path)
        .join(AlbumPhoto, AlbumPhoto.photo_id == Photo.id)
        .filter(AlbumPhoto.album_id == album.id)
        .order_by(AlbumPhoto.position)
    )
    return [path for (path,) in rows]


def _wait_for_jobs(timeout=10):
    deadline = time.time() + timeout
    db = SessionLocal()
    try:
        while time.time() < deadline:
            if not db.query(Job).filter(Job.status.in_(("queued", "running"))).count():
                return
            db.expire_all()
            time.sleep(0.1)
        raise AssertionError("jobs didn't finish")
    finally:
        db.close()


def _sync(db, rule):
    return folder_album_service.sync(db, [rule])


def test_sync_mirrors_the_folder_tree(tmp_path):
    db = SessionLocal()
    try:
        _photo(db, tmp_path, "Slides/1974/Roll 1/b.jpg")
        _photo(db, tmp_path, "Slides/1974/Roll 1/a.jpg")
        _photo(db, tmp_path, "Slides/1975/c.jpg")
        _photo(db, tmp_path, "Elsewhere/d.jpg")
        rule = _rule(db, tmp_path, "Slides")

        result = _sync(db, rule)

        assert result.albums_created == 4
        slides, y1974, roll, y1975 = (_album(db, n) for n in ("Slides", "1974", "Roll 1", "1975"))
        assert slides.parent_id is None
        assert y1974.parent_id == slides.id
        assert roll.parent_id == y1974.id
        assert y1975.parent_id == slides.id
        # Only direct photos, in filename order; container folders hold none.
        assert _photo_paths(db, roll) == ["Slides/1974/Roll 1/a.jpg", "Slides/1974/Roll 1/b.jpg"]
        assert _photo_paths(db, y1974) == []
        assert db.query(Album).filter(Album.name == "Elsewhere").first() is None

        # A second sync changes nothing.
        again = _sync(db, rule)
        assert (again.albums_created, again.photos_added, again.photos_removed) == (0, 0, 0)
    finally:
        db.close()


def test_whole_root_rule_names_the_top_album_after_the_root(tmp_path):
    db = SessionLocal()
    try:
        _photo(db, tmp_path, "top.jpg")
        _photo(db, tmp_path, "Trip/x.jpg")
        rule = _rule(db, tmp_path, "")
        _sync(db, rule)
        archive = _album(db, "Archive")
        assert _photo_paths(db, archive) == ["top.jpg"]
        assert _album(db, "Trip").parent_id == archive.id
    finally:
        db.close()


def test_new_photos_and_folders_are_picked_up_on_later_syncs(tmp_path):
    db = SessionLocal()
    try:
        _photo(db, tmp_path, "Slides/a.jpg")
        rule = _rule(db, tmp_path, "Slides")
        _sync(db, rule)

        _photo(db, tmp_path, "Slides/b.jpg")
        _photo(db, tmp_path, "Slides/New Roll/c.jpg")
        result = _sync(db, rule)

        assert result.albums_created == 1
        assert _photo_paths(db, _album(db, "Slides")) == ["Slides/a.jpg", "Slides/b.jpg"]
        assert _album(db, "New Roll").parent_id == _album(db, "Slides").id
    finally:
        db.close()


def test_hand_edits_survive_syncs(tmp_path):
    db = SessionLocal()
    try:
        keep = _photo(db, tmp_path, "Slides/keep.jpg")
        drop = _photo(db, tmp_path, "Slides/drop.jpg")
        extra = _photo(db, tmp_path, "Other/extra.jpg")
        rule = _rule(db, tmp_path, "Slides")
        _sync(db, rule)
        slides = _album(db, "Slides")

        # Remove one by hand, add one from another folder by hand.
        db.delete(db.get(AlbumPhoto, (slides.id, drop.id)))
        db.commit()
        folder_album_service.remember_removals(db, slides.id, [drop.id])
        db.add(AlbumPhoto(album_id=slides.id, photo_id=extra.id, position=99))
        db.commit()

        _sync(db, rule)
        assert sorted(_photo_paths(db, slides)) == ["Other/extra.jpg", "Slides/keep.jpg"]

        folder_album_service.forget_removals(db, slides.id)
        _sync(db, rule)
        assert sorted(_photo_paths(db, slides)) == [
            "Other/extra.jpg",
            "Slides/drop.jpg",
            "Slides/keep.jpg",
        ]
        assert keep.id
    finally:
        db.close()


def test_a_moved_photo_follows_its_folder(tmp_path):
    db = SessionLocal()
    try:
        photo = _photo(db, tmp_path, "Slides/A/x.jpg")
        _photo(db, tmp_path, "Slides/B/y.jpg")
        rule = _rule(db, tmp_path, "Slides")
        _sync(db, rule)

        photo.relative_path = "Slides/B/x.jpg"  # what a scan does for a move
        db.commit()
        result = _sync(db, rule)

        assert result.photos_removed == 1 and result.photos_added == 1
        assert _photo_paths(db, _album(db, "A")) == []
        # Photos arriving later go at the end, like hand-added ones.
        assert _photo_paths(db, _album(db, "B")) == ["Slides/B/y.jpg", "Slides/B/x.jpg"]
    finally:
        db.close()


def test_combine_moves_photos_folders_and_future_subfolders(tmp_path):
    db = SessionLocal()
    try:
        _photo(db, tmp_path, "Slides/Roll 1/a.jpg")
        _photo(db, tmp_path, "Slides/Roll 2/b.jpg")
        rule = _rule(db, tmp_path, "Slides")
        _sync(db, rule)
        roll1, roll2 = _album(db, "Roll 1"), _album(db, "Roll 2")

        album_tree_service.combine_albums(db, roll2, roll1)

        assert db.get(Album, roll2.id) is None
        assert sorted(_photo_paths(db, roll1)) == ["Slides/Roll 1/a.jpg", "Slides/Roll 2/b.jpg"]
        # A new photo in Roll 2's folder now lands in Roll 1, and a new
        # subfolder of it becomes a sub-album of Roll 1.
        _photo(db, tmp_path, "Slides/Roll 2/c.jpg")
        _photo(db, tmp_path, "Slides/Roll 2/Extras/d.jpg")
        result = _sync(db, rule)
        assert result.albums_created == 1
        assert "Slides/Roll 2/c.jpg" in _photo_paths(db, roll1)
        assert _album(db, "Extras").parent_id == roll1.id
    finally:
        db.close()


def test_flatten_absorbs_sub_albums_and_future_subfolders(tmp_path):
    db = SessionLocal()
    try:
        _photo(db, tmp_path, "Christmas/top.jpg")
        _photo(db, tmp_path, "Christmas/Roll A/a.jpg")
        _photo(db, tmp_path, "Christmas/Roll A/Deep/b.jpg")
        rule = _rule(db, tmp_path, "Christmas")
        _sync(db, rule)
        christmas = _album(db, "Christmas")

        album_tree_service.flatten_album(db, christmas)

        assert db.query(Album).count() == 1
        assert len(_photo_paths(db, christmas)) == 3
        _photo(db, tmp_path, "Christmas/Roll B/c.jpg")
        result = _sync(db, rule)
        assert result.albums_created == 0
        assert "Christmas/Roll B/c.jpg" in _photo_paths(db, christmas)
    finally:
        db.close()


def test_deleting_a_folder_album_moves_children_up_and_leaves_the_folder_out(tmp_path):
    db = SessionLocal()
    try:
        _photo(db, tmp_path, "Slides/1974/a.jpg")
        _photo(db, tmp_path, "Slides/1974/Roll 1/b.jpg")
        rule = _rule(db, tmp_path, "Slides")
        _sync(db, rule)
        slides, y1974, roll = (_album(db, n) for n in ("Slides", "1974", "Roll 1"))

        moved = album_tree_service.delete_album(db, y1974)

        assert [a.id for a in moved] == [roll.id]
        db.refresh(roll)
        assert roll.parent_id == slides.id
        _photo(db, tmp_path, "Slides/1974/Roll 2/c.jpg")
        result = _sync(db, rule)
        assert db.query(Album).filter(Album.name == "1974").first() is None
        # A new subfolder of the left-out folder goes up a level too.
        assert result.albums_created == 1
        assert _album(db, "Roll 2").parent_id == slides.id
    finally:
        db.close()


def test_moving_an_album_cant_put_it_inside_itself(tmp_path):
    db = SessionLocal()
    try:
        _photo(db, tmp_path, "Slides/1974/a.jpg")
        _sync(db, _rule(db, tmp_path, "Slides"))
        slides, y1974 = _album(db, "Slides"), _album(db, "1974")
        try:
            album_tree_service.move_album(db, slides, y1974)
            raise AssertionError("expected TreeError")
        except album_tree_service.TreeError:
            pass
        album_tree_service.move_album(db, y1974, None)
        assert y1974.parent_id is None
    finally:
        db.close()


def test_plex_export_mirrors_the_tree_and_follows_moves(tmp_path):
    db = SessionLocal()
    try:
        _photo(db, tmp_path, "Slides/1974/Roll 1/a.jpg")
        rule = _rule(db, tmp_path, "Slides", plex_visible=True)
        _sync(db, rule)
        roll = _album(db, "Roll 1")
        albums_dir = os.path.join(get_settings().plex_export_dir, "albums")

        link = db.query(AlbumPhoto).filter(AlbumPhoto.album_id == roll.id).one()
        assert os.path.dirname(link.exported_symlink_path) == os.path.join(
            albums_dir, "Slides", "1974", "Roll 1"
        )
        assert os.path.isfile(link.exported_symlink_path)

        # Move Roll 1 to the top level: the link moves and the old folders go.
        album_tree_service.move_album(db, roll, None)
        album_export_service.rebuild_export(db, roll)
        db.refresh(link)
        assert os.path.dirname(link.exported_symlink_path) == os.path.join(albums_dir, "Roll 1")
        assert os.path.isfile(link.exported_symlink_path)  # relative target still resolves
        assert not os.path.exists(os.path.join(albums_dir, "Slides", "1974", "Roll 1"))
    finally:
        db.close()


def test_sibling_folder_names_only_need_to_be_unique_among_siblings(tmp_path):
    db = SessionLocal()
    try:
        _photo(db, tmp_path, "Slides/1974/Roll 1/a.jpg")
        _photo(db, tmp_path, "Slides/1975/Roll 1/b.jpg")
        _sync(db, _rule(db, tmp_path, "Slides", plex_visible=True))
        slugs = sorted(a.export_slug for a in db.query(Album).filter(Album.name == "Roll 1"))
        assert slugs == ["Roll 1", "Roll 1"]
    finally:
        db.close()


def test_rule_api_lists_folders_rejects_overlaps_and_detaches_on_delete(client, tmp_path):
    db = SessionLocal()
    try:
        _photo(db, tmp_path, "Slides/1974/a.jpg")
        (tmp_path / "Slides" / ".hidden").mkdir()
        root_id = _root(db, tmp_path).id
    finally:
        db.close()

    listing = client.get(f"/api/library-roots/{root_id}/folders", params={"path": "Slides"})
    assert listing.status_code == 200
    assert listing.json() == {"path": "Slides", "folders": ["1974"]}
    assert (
        client.get(f"/api/library-roots/{root_id}/folders", params={"path": "../"}).status_code
        == 400
    )

    response = client.post(
        "/api/folder-album-rules", json={"library_root_id": root_id, "folder_path": "Slides/"}
    )
    assert response.status_code == 200
    rule = response.json()
    assert rule["folder_path"] == "Slides"

    overlap = client.post(
        "/api/folder-album-rules", json={"library_root_id": root_id, "folder_path": "Slides/1974"}
    )
    assert overlap.status_code == 400

    # Creating the rule queued its first sync.
    _wait_for_jobs()
    listed = client.get("/api/folder-album-rules").json()
    assert listed[0]["album_count"] == 2

    album = next(a for a in client.get("/api/albums").json() if a["name"] == "1974")
    assert album["folder_sources"][0]["folder_path"] == os.path.join("Slides", "1974")
    assert album["ancestors"] == [{"id": album["parent_id"], "name": "Slides"}]

    assert client.delete(f"/api/folder-album-rules/{rule['id']}").status_code == 200
    db = SessionLocal()
    try:
        assert db.query(AlbumFolder).count() == 0
        assert {ap.source for ap in db.query(AlbumPhoto)} == {"manual"}
        assert db.query(Album).count() == 2
    finally:
        db.close()


def test_removing_from_a_folder_album_via_api_is_remembered(client, tmp_path):
    db = SessionLocal()
    try:
        photo = _photo(db, tmp_path, "Slides/a.jpg")
        rule = _rule(db, tmp_path, "Slides")
        _sync(db, rule)
        album_id = _album(db, "Slides").id
        photo_id = photo.id
        rule_id = rule.id
    finally:
        db.close()

    client.post(
        f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [photo_id], "remove": True}
    )
    assert client.get(f"/api/albums/{album_id}").json()["excluded_count"] == 1
    db = SessionLocal()
    try:
        _sync(db, db.get(FolderAlbumRule, rule_id))
        assert _photo_paths(db, db.get(Album, album_id)) == []
    finally:
        db.close()

    client.post(f"/api/albums/{album_id}/photos/bulk", json={"photo_ids": [photo_id]})
    assert client.get(f"/api/albums/{album_id}").json()["excluded_count"] == 0


def test_a_scan_queues_a_sync_that_creates_the_albums(client, tmp_path):
    (tmp_path / "Slides" / "1974").mkdir(parents=True)
    Image.new("RGB", (4, 4)).save(tmp_path / "Slides" / "1974" / "a.jpg", format="JPEG")
    db = SessionLocal()
    try:
        root_id = _root(db, tmp_path).id
    finally:
        db.close()

    client.post(
        "/api/folder-album-rules",
        json={"library_root_id": root_id, "folder_path": "Slides", "plex_visible": True},
    )
    _wait_for_jobs()
    assert client.get("/api/albums").json() == []  # nothing scanned yet

    client.post(f"/api/settings/library-roots/{root_id}/scan")
    _wait_for_jobs(timeout=30)

    albums = {a["name"]: a for a in client.get("/api/albums").json()}
    assert set(albums) == {"Slides", "1974"}
    assert albums["1974"]["photo_count"] == 1
    assert albums["1974"]["mode"] == "plex_visible"
    db = SessionLocal()
    try:
        types = [j.type for j in db.query(Job).order_by(Job.id)]
        assert types[-3:] == ["scan", "import_convert", "folder_album_sync"]
        link = db.query(AlbumPhoto).one().exported_symlink_path
        assert link.endswith(os.path.join("albums", "Slides", "1974", os.path.basename(link)))
        assert os.path.isfile(link)
    finally:
        db.close()


def _scan(db, tmp_path):
    from app.services import scan_service

    scan_service.scan_library_root(db, _root(db, tmp_path))


def test_renaming_a_folder_on_disk_keeps_its_albums(tmp_path):
    db = SessionLocal()
    try:
        for name in ("a", "b"):
            path = tmp_path / "Slides" / "1974" / "Roll 1" / f"{name}.jpg"
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (4, 4), color=(200, 10, 10) if name == "a" else (10, 10, 200)).save(
                path, format="JPEG"
            )
        _scan(db, tmp_path)
        rule = _rule(db, tmp_path, "Slides", plex_visible=True)
        _sync(db, rule)
        y1974, roll = _album(db, "1974"), _album(db, "Roll 1")
        roll.name = "First roll"  # renamed by hand: keeps its name
        db.commit()

        os.rename(tmp_path / "Slides" / "1974", tmp_path / "Slides" / "1974 Summer")
        _scan(db, tmp_path)
        result = _sync(db, rule)

        assert result.folders_followed == 2
        assert result.albums_created == 0 and result.photos_removed == 0
        db.refresh(y1974)
        db.refresh(roll)
        assert y1974.name == "1974 Summer"
        assert roll.name == "First roll" and roll.parent_id == y1974.id
        assert len(_photo_paths(db, roll)) == 2
        # Plex follows the rename.
        link = db.query(AlbumPhoto).filter(AlbumPhoto.album_id == roll.id).first()
        assert "1974 Summer" in link.exported_symlink_path
        assert os.path.isfile(link.exported_symlink_path)
    finally:
        db.close()


def test_moving_a_folder_deeper_on_disk_keeps_its_album(tmp_path):
    db = SessionLocal()
    try:
        path = tmp_path / "Slides" / "1974" / "a.jpg"
        path.parent.mkdir(parents=True)
        Image.new("RGB", (4, 4)).save(path, format="JPEG")
        _scan(db, tmp_path)
        rule = _rule(db, tmp_path, "Slides")
        _sync(db, rule)
        album_id = _album(db, "1974").id

        (tmp_path / "Slides" / "Archive").mkdir()
        os.rename(tmp_path / "Slides" / "1974", tmp_path / "Slides" / "Archive" / "1974")
        _scan(db, tmp_path)
        result = _sync(db, rule)

        assert result.folders_followed == 1
        mapping = db.query(AlbumFolder).filter(AlbumFolder.album_id == album_id).one()
        assert mapping.folder_path == os.path.join("Slides", "Archive", "1974")
        assert _photo_paths(db, db.get(Album, album_id)) == ["Slides/Archive/1974/a.jpg"]
        # The new in-between folder gets its own album; 1974 isn't moved under
        # it (the tree is yours once made).
        assert _album(db, "Archive").parent_id == _album(db, "Slides").id
    finally:
        db.close()


def test_renaming_a_parent_folder_keeps_combined_albums(tmp_path):
    db = SessionLocal()
    try:
        for roll, color in (("Roll 1", (200, 10, 10)), ("Roll 2", (10, 10, 200))):
            path = tmp_path / "Slides" / "1974" / roll / "a.jpg"
            path.parent.mkdir(parents=True)
            Image.new("RGB", (4, 4), color=color).save(path, format="JPEG")
        _scan(db, tmp_path)
        rule = _rule(db, tmp_path, "Slides")
        _sync(db, rule)
        roll1 = _album(db, "Roll 1")
        album_tree_service.combine_albums(db, _album(db, "Roll 2"), roll1)

        os.rename(tmp_path / "Slides" / "1974", tmp_path / "Slides" / "1974 Summer")
        _scan(db, tmp_path)
        result = _sync(db, rule)

        assert result.albums_created == 0 and result.photos_removed == 0
        folders = sorted(
            m.folder_path for m in db.query(AlbumFolder).filter(AlbumFolder.album_id == roll1.id)
        )
        assert folders == [
            os.path.join("Slides", "1974 Summer", "Roll 1"),
            os.path.join("Slides", "1974 Summer", "Roll 2"),
        ]
        assert len(_photo_paths(db, roll1)) == 2
    finally:
        db.close()


def test_widening_a_source_nests_its_albums_in_the_new_top_album(tmp_path):
    db = SessionLocal()
    try:
        _photo(db, tmp_path, "Slides/1974/a.jpg")
        _photo(db, tmp_path, "Slides/1975/b.jpg")
        rule = _rule(db, tmp_path, "Slides/1974")
        _sync(db, rule)
        y1974 = _album(db, "1974")
        assert y1974.parent_id is None

        folder_album_service.change_rule_folder(db, rule, "Slides")
        _sync(db, rule)

        slides = _album(db, "Slides")
        db.refresh(y1974)
        assert y1974.parent_id == slides.id
        assert _album(db, "1975").parent_id == slides.id
    finally:
        db.close()


def test_narrowing_a_source_turns_albums_outside_it_into_ordinary_albums(tmp_path):
    db = SessionLocal()
    try:
        _photo(db, tmp_path, "Slides/1974/a.jpg")
        _photo(db, tmp_path, "Slides/1975/b.jpg")
        rule = _rule(db, tmp_path, "Slides")
        _sync(db, rule)
        y1975 = _album(db, "1975")

        let_go = folder_album_service.change_rule_folder(db, rule, "Slides/1974")
        _sync(db, rule)

        assert let_go == 2  # Slides and Slides/1975
        db.refresh(y1975)
        assert _photo_paths(db, y1975) == ["Slides/1975/b.jpg"]  # kept, now hand-added
        assert {
            ap.source for ap in db.query(AlbumPhoto).filter(AlbumPhoto.album_id == y1975.id)
        } == {"manual"}
        folders = {m.folder_path for m in db.query(AlbumFolder)}
        assert folders == {os.path.join("Slides", "1974")}
    finally:
        db.close()


def test_rule_api_changes_the_folder(client, tmp_path):
    db = SessionLocal()
    try:
        _photo(db, tmp_path, "Slides/1974/a.jpg")
        _photo(db, tmp_path, "Other/x.jpg")
        root_id = _root(db, tmp_path).id
    finally:
        db.close()
    rule = client.post(
        "/api/folder-album-rules", json={"library_root_id": root_id, "folder_path": "Slides"}
    ).json()
    other = client.post(
        "/api/folder-album-rules", json={"library_root_id": root_id, "folder_path": "Other"}
    ).json()
    _wait_for_jobs()

    clash = client.patch(f"/api/folder-album-rules/{rule['id']}", json={"folder_path": ""})
    assert clash.status_code == 400  # would overlap "Other"
    assert client.delete(f"/api/folder-album-rules/{other['id']}").status_code == 200

    changed = client.patch(
        f"/api/folder-album-rules/{rule['id']}", json={"folder_path": "Slides/1974"}
    )
    assert changed.status_code == 200
    assert changed.json()["folder_path"] == os.path.join("Slides", "1974")
    _wait_for_jobs()  # the change queued a sync; let it finish before teardown


def test_albums_report_a_total_across_their_sub_albums(client, tmp_path):
    db = SessionLocal()
    try:
        shared = _photo(db, tmp_path, "Slides/1974/a.jpg")
        _photo(db, tmp_path, "Slides/1975/b.jpg")
        rule = _rule(db, tmp_path, "Slides")
        _sync(db, rule)
        # The same photo in two sub-albums counts once in the parent's total.
        db.add(AlbumPhoto(album_id=_album(db, "1975").id, photo_id=shared.id, position=9))
        db.commit()
    finally:
        db.close()
    albums = {a["name"]: a for a in client.get("/api/albums").json()}
    assert albums["Slides"]["photo_count"] == 0
    assert albums["Slides"]["total_photo_count"] == 2
    assert albums["1975"]["total_photo_count"] == 2


def test_combining_via_api_can_rename_the_kept_album(client, tmp_path):
    db = SessionLocal()
    try:
        _photo(db, tmp_path, "Trips/Spring/a.jpg")
        _photo(db, tmp_path, "Trips/Autumn/b.jpg")
        rule = _rule(db, tmp_path, "Trips", plex_visible=True)
        _sync(db, rule)
        source_id, target_id = _album(db, "Autumn").id, _album(db, "Spring").id
    finally:
        db.close()
    combined = client.post(
        f"/api/albums/{source_id}/combine", json={"target_id": target_id, "name": " Mid 70s "}
    ).json()
    assert combined["name"] == "Mid 70s"
    assert combined["photo_count"] == 2
    _wait_for_jobs()

    db = SessionLocal()
    try:
        albums_dir = os.path.join(get_settings().plex_export_dir, "albums", "Trips")
        names = os.listdir(albums_dir)
        assert names == ["Mid 70s"]
        assert len(os.listdir(os.path.join(albums_dir, "Mid 70s"))) == 2
    finally:
        db.close()
