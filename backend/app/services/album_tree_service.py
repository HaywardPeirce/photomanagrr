"""Reorganizing the album tree: move, combine, flatten, and deleting an
album that has sub-albums. Plex mirrors the tree, so each of these changes
the database here and returns the album whose Plex folders need
rebuilding; the caller queues that as an album_export 'rebuild' job.

Folder mappings (AlbumFolder) move along with photos, so later scans keep
following the new layout."""

from sqlalchemy.orm import Session as DBSession

from app.models import Album, AlbumFolder, AlbumPhoto, AlbumPhotoExclusion
from app.services import album_export_service


class TreeError(ValueError):
    pass


def reslug(db: DBSession, album: Album) -> None:
    """After an album's parent changed: give it a folder name that's unique
    among its new siblings, if it needs one at all."""
    album.export_slug = None
    db.flush()
    if album_export_service.needs_export_folder(db, album):
        album_export_service.ensure_export_slugs(db, album)


def _check_not_inside(db: DBSession, album: Album, target: Album) -> None:
    if target.id == album.id or album.id in {
        a.id for a in album_export_service.ancestors(db, target)
    }:
        raise TreeError(f'"{target.name}" is inside "{album.name}"')


def move_album(db: DBSession, album: Album, new_parent: Album | None) -> Album:
    """Puts the album (and everything below it) under `new_parent`, or at
    the top level when None."""
    if new_parent is not None:
        _check_not_inside(db, album, new_parent)
    new_parent_id = new_parent.id if new_parent is not None else None
    if album.parent_id == new_parent_id:
        return album
    old_parent = db.get(Album, album.parent_id) if album.parent_id is not None else None
    album.parent_id = new_parent_id
    reslug(db, album)
    album_export_service.release_export_slugs(db, old_parent)
    db.commit()
    return album


def _move_contents(db: DBSession, source: Album, target: Album, flatten: bool) -> None:
    """Moves photos (keeping how each was added), removal memory and folder
    mappings from `source` into `target`."""
    target_photo_ids = {
        photo_id
        for (photo_id,) in db.query(AlbumPhoto.photo_id).filter(AlbumPhoto.album_id == target.id)
    }
    next_position = max(
        [ap.position for ap in db.query(AlbumPhoto).filter(AlbumPhoto.album_id == target.id)] or [0]
    )
    for album_photo in (
        db.query(AlbumPhoto)
        .filter(AlbumPhoto.album_id == source.id)
        .order_by(AlbumPhoto.position)
        .all()
    ):
        if album_photo.photo_id in target_photo_ids:
            continue
        next_position += 1
        db.add(
            AlbumPhoto(
                album_id=target.id,
                photo_id=album_photo.photo_id,
                position=next_position,
                source=album_photo.source,
            )
        )
        target_photo_ids.add(album_photo.photo_id)
    for exclusion in db.query(AlbumPhotoExclusion).filter(
        AlbumPhotoExclusion.album_id == source.id
    ):
        if db.get(AlbumPhotoExclusion, (target.id, exclusion.photo_id)) is None:
            db.add(AlbumPhotoExclusion(album_id=target.id, photo_id=exclusion.photo_id))
    for mapping in db.query(AlbumFolder).filter(AlbumFolder.album_id == source.id):
        mapping.album_id = target.id
        if flatten:
            mapping.include_subfolders = True
    db.flush()


def _delete_emptied(db: DBSession, album: Album) -> None:
    """Deletes an album whose contents were moved elsewhere, taking its own
    links out of Plex first."""
    album_export_service.unexport_album(db, album)
    db.delete(album)
    db.flush()


def combine_albums(db: DBSession, source: Album, target: Album) -> Album:
    """Merges `source` into `target`: its photos and folders join the
    target, its sub-albums become the target's, and `source` is deleted."""
    _check_not_inside(db, source, target)
    _move_contents(db, source, target, flatten=False)
    for child in db.query(Album).filter(Album.parent_id == source.id).all():
        child.parent_id = target.id
        reslug(db, child)
    old_parent = db.get(Album, source.parent_id) if source.parent_id is not None else None
    _delete_emptied(db, source)
    album_export_service.release_export_slugs(db, old_parent)
    if album_export_service.needs_export_folder(db, target):
        album_export_service.ensure_export_slugs(db, target)
    db.commit()
    return target


def flatten_album(db: DBSession, album: Album) -> Album:
    """Pulls every photo from the albums below into this one and deletes
    them. Folders found below it later join this album too."""
    below = album_export_service.descendants(db, album)
    for item in below:
        _move_contents(db, item, album, flatten=True)
    for mapping in db.query(AlbumFolder).filter(AlbumFolder.album_id == album.id):
        mapping.include_subfolders = True
    # Deepest first, so no album is deleted while it still has children.
    for item in reversed(below):
        _delete_emptied(db, item)
    album_export_service.release_export_slugs(db, album)
    db.commit()
    return album


def delete_album(db: DBSession, album: Album) -> list[Album]:
    """Deletes the album, moving its sub-albums up to its parent. Its folder
    mappings stay with no album, so later scans leave those folders out.
    Returns the moved sub-albums (their Plex folders need rebuilding)."""
    children = db.query(Album).filter(Album.parent_id == album.id).all()
    parent = db.get(Album, album.parent_id) if album.parent_id is not None else None
    for child in children:
        child.parent_id = album.parent_id
    db.flush()
    for child in children:
        reslug(db, child)
    album_export_service.unexport_album(db, album)
    db.query(AlbumFolder).filter(AlbumFolder.album_id == album.id).update(
        {AlbumFolder.album_id: None}, synchronize_session=False
    )
    db.delete(album)
    db.flush()
    album_export_service.release_export_slugs(db, parent)
    db.commit()
    return children
