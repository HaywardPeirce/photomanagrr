from sqlalchemy import func
from sqlalchemy.orm import Session as DBSession

from app.models import Album, AlbumFolder, AlbumPhoto, AlbumPhotoExclusion, Derivative, LibraryRoot


def attach_album_presentation(db: DBSession, albums: list[Album]) -> None:
    """Attaches photo_count/child_count/cover/ancestors/folder details to
    each Album instance so AlbumOut (from_attributes=True) can serialize
    them without an extra round-trip per album. Shared between the /albums
    and /photos routers (the latter for a photo's "which albums is this in"
    list)."""
    album_ids = [a.id for a in albums]
    if not album_ids:
        return

    count_map = dict(
        db.query(AlbumPhoto.album_id, func.count(AlbumPhoto.photo_id))
        .filter(AlbumPhoto.album_id.in_(album_ids))
        .group_by(AlbumPhoto.album_id)
        .all()
    )
    child_map = dict(
        db.query(Album.parent_id, func.count(Album.id))
        .filter(Album.parent_id.in_(album_ids))
        .group_by(Album.parent_id)
        .all()
    )
    excluded_map = dict(
        db.query(AlbumPhotoExclusion.album_id, func.count(AlbumPhotoExclusion.photo_id))
        .filter(AlbumPhotoExclusion.album_id.in_(album_ids))
        .group_by(AlbumPhotoExclusion.album_id)
        .all()
    )
    root_labels = dict(db.query(LibraryRoot.id, LibraryRoot.label).all())
    sources_map: dict[int, list[dict]] = {}
    for mapping in (
        db.query(AlbumFolder)
        .filter(AlbumFolder.album_id.in_(album_ids))
        .order_by(AlbumFolder.folder_path)
    ):
        sources_map.setdefault(mapping.album_id, []).append(
            {
                "library_root_id": mapping.library_root_id,
                "library_root_label": root_labels.get(mapping.library_root_id, ""),
                "folder_path": mapping.folder_path,
                "include_subfolders": mapping.include_subfolders,
            }
        )
    # The whole tree is small (names and parent ids only), so ancestors are
    # walked in memory rather than queried per album.
    tree = {
        album_id: (name, parent_id)
        for album_id, name, parent_id in db.query(Album.id, Album.name, Album.parent_id)
    }

    first_photo_map: dict[int, int] = {}
    photos_by_album: dict[int, set[int]] = {}
    rows = db.query(AlbumPhoto.album_id, AlbumPhoto.photo_id).order_by(
        AlbumPhoto.album_id, AlbumPhoto.position
    )
    for album_id, photo_id in rows:
        first_photo_map.setdefault(album_id, photo_id)
        photos_by_album.setdefault(album_id, set()).add(photo_id)

    children: dict[int, list[int]] = {}
    for album_id, (_name, parent_id) in sorted(tree.items()):
        if parent_id is not None:
            children.setdefault(parent_id, []).append(album_id)

    def first_photo(album_id: int) -> int | None:
        """The album's first photo, or for an album holding only sub-albums,
        the first photo found below it."""
        frontier, seen = [album_id], set()
        while frontier:
            current = frontier.pop(0)
            if current in seen:
                continue
            seen.add(current)
            if current in first_photo_map:
                return first_photo_map[current]
            frontier.extend(children.get(current, []))
        return None

    def subtree_photos(album_id: int) -> set[int]:
        """Photos in the album and everything inside it, each counted once."""
        found: set[int] = set()
        frontier, seen = [album_id], set()
        while frontier:
            current = frontier.pop()
            if current in seen:
                continue
            seen.add(current)
            found |= photos_by_album.get(current, set())
            frontier.extend(children.get(current, []))
        return found

    cover_by_album = {album.id: album.cover_photo_id or first_photo(album.id) for album in albums}
    cover_photo_ids = {cover for cover in cover_by_album.values() if cover}
    thumb_map = {}
    if cover_photo_ids:
        thumb_map = dict(
            db.query(Derivative.photo_id, Derivative.id)
            .filter(Derivative.photo_id.in_(cover_photo_ids), Derivative.kind == "thumbnail")
            .all()
        )

    for album in albums:
        album.photo_count = count_map.get(album.id, 0)
        album.child_count = child_map.get(album.id, 0)
        album.total_photo_count = (
            len(subtree_photos(album.id)) if album.child_count else album.photo_count
        )
        album.excluded_count = excluded_map.get(album.id, 0)
        album.folder_sources = sources_map.get(album.id, [])
        cover_id = cover_by_album[album.id]
        album.cover_thumbnail_derivative_id = thumb_map.get(cover_id) if cover_id else None
        chain = []
        seen = {album.id}
        parent_id = album.parent_id
        while parent_id is not None and parent_id in tree and parent_id not in seen:
            name, next_parent = tree[parent_id]
            chain.append({"id": parent_id, "name": name})
            seen.add(parent_id)
            parent_id = next_parent
        album.ancestors = list(reversed(chain))
