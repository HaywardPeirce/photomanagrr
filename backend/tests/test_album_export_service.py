import os

from PIL import Image

from app.db.session import SessionLocal
from app.models import Album, AlbumPhoto, LibraryRoot, Photo
from app.services import album_export_service, conversion_service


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


def _make_album(name="Vacation", mode="tool_only"):
    db = SessionLocal()
    try:
        album = Album(name=name, mode=mode)
        if mode == "plex_visible":
            album.export_slug = album_export_service.folder_name_for(db, name, None)
        db.add(album)
        db.commit()
        db.refresh(album)
        return album.id
    finally:
        db.close()


def test_export_photo_creates_relative_symlink(tmp_path):
    photo_id = _make_photo(tmp_path)
    album_id = _make_album(mode="plex_visible")

    db = SessionLocal()
    try:
        album = db.get(Album, album_id)
        photo = db.get(Photo, photo_id)
        album_photo = AlbumPhoto(album_id=album_id, photo_id=photo_id, position=1)
        db.add(album_photo)
        db.commit()

        album_export_service.export_photo_to_album(db, album, album_photo, photo)

        assert album_photo.exported_symlink_path is not None
        assert os.path.islink(album_photo.exported_symlink_path)

        link_target = os.readlink(album_photo.exported_symlink_path)
        assert not os.path.isabs(link_target), "symlink must be relative, not absolute"

        # The symlink must actually resolve to real bytes on disk.
        resolved = os.path.join(os.path.dirname(album_photo.exported_symlink_path), link_target)
        assert os.path.isfile(resolved)
    finally:
        db.close()


def test_export_photo_auto_converts_if_no_viewable_exists(tmp_path):
    photo_id = _make_photo(tmp_path)
    album_id = _make_album(mode="plex_visible")

    db = SessionLocal()
    try:
        album = db.get(Album, album_id)
        photo = db.get(Photo, photo_id)
        album_photo = AlbumPhoto(album_id=album_id, photo_id=photo_id, position=1)
        db.add(album_photo)
        db.commit()

        assert album_photo.exported_derivative_id is None
        album_export_service.export_photo_to_album(db, album, album_photo, photo)
        assert album_photo.exported_derivative_id is not None
    finally:
        db.close()


def test_unexport_photo_removes_symlink(tmp_path):
    photo_id = _make_photo(tmp_path)
    album_id = _make_album(mode="plex_visible")

    db = SessionLocal()
    try:
        album = db.get(Album, album_id)
        photo = db.get(Photo, photo_id)
        album_photo = AlbumPhoto(album_id=album_id, photo_id=photo_id, position=1)
        db.add(album_photo)
        db.commit()
        album_export_service.export_photo_to_album(db, album, album_photo, photo)
        symlink_path = album_photo.exported_symlink_path

        album_export_service.unexport_photo_from_album(db, album_photo)

        assert not os.path.lexists(symlink_path)
        assert album_photo.exported_symlink_path is None
        assert album_photo.exported_derivative_id is None
    finally:
        db.close()


def test_rename_moves_the_plex_folder_and_links_still_resolve(client, tmp_path):
    photo_id = _make_photo(tmp_path)
    album_id = _make_album(name="Original Name", mode="plex_visible")

    db = SessionLocal()
    try:
        album = db.get(Album, album_id)
        album_photo = AlbumPhoto(album_id=album_id, photo_id=photo_id, position=1)
        db.add(album_photo)
        db.commit()
        album_export_service.export_photo_to_album(db, album, album_photo, db.get(Photo, photo_id))
        old_dir = os.path.dirname(album_photo.exported_symlink_path)
        assert os.path.basename(old_dir) == "Original Name"
    finally:
        db.close()

    client.patch(f"/api/albums/{album_id}", json={"name": "Lake trip: 1974"})

    db = SessionLocal()
    try:
        album = db.get(Album, album_id)
        album_photo = db.get(AlbumPhoto, (album_id, photo_id))
        # Plex shows the folder name; unsafe characters become spaces.
        assert album.export_slug == "Lake trip 1974"
        assert not os.path.exists(old_dir)
        assert os.path.dirname(album_photo.exported_symlink_path).endswith("Lake trip 1974")
        # os.path.exists follows the symlink: the relative target still resolves.
        assert os.path.exists(album_photo.exported_symlink_path)
    finally:
        db.close()


def test_folder_names_are_unique_ignoring_case():
    _make_album(name="Trips", mode="plex_visible")
    db = SessionLocal()
    try:
        assert album_export_service.folder_name_for(db, "trips", None) == "trips (2)"
        assert album_export_service.folder_name_for(db, "../..", None) == "Album"
    finally:
        db.close()


def test_unexport_album_removes_whole_folder(tmp_path):
    photo_id = _make_photo(tmp_path)
    album_id = _make_album(mode="plex_visible")

    db = SessionLocal()
    try:
        album = db.get(Album, album_id)
        photo = db.get(Photo, photo_id)
        album_photo = AlbumPhoto(album_id=album_id, photo_id=photo_id, position=1)
        db.add(album_photo)
        db.commit()
        album_export_service.export_photo_to_album(db, album, album_photo, photo)
        album_dir = os.path.dirname(album_photo.exported_symlink_path)
        assert os.path.isdir(album_dir)

        album_export_service.unexport_album(db, album)

        assert not os.path.isdir(album_dir)
        db.refresh(album_photo)
        assert album_photo.exported_symlink_path is None
    finally:
        db.close()


def test_on_derivative_changed_repoints_symlink(tmp_path):
    photo_id = _make_photo(tmp_path)
    album_id = _make_album(mode="plex_visible")

    db = SessionLocal()
    try:
        album = db.get(Album, album_id)
        photo = db.get(Photo, photo_id)
        album_photo = AlbumPhoto(album_id=album_id, photo_id=photo_id, position=1)
        db.add(album_photo)
        db.commit()
        album_export_service.export_photo_to_album(db, album, album_photo, photo)
        first_derivative_id = album_photo.exported_derivative_id

        # Re-convert at a different quality -- produces a new current derivative.
        conversion_service.convert_to_viewable(db, photo, "JPEG", 40)
        album_export_service.on_derivative_changed(db, photo_id)

        db.refresh(album_photo)
        assert album_photo.exported_derivative_id != first_derivative_id
        assert os.path.lexists(album_photo.exported_symlink_path)
    finally:
        db.close()
