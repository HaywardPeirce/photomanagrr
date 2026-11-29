from sqlalchemy import func
from sqlalchemy.orm import Session as DBSession

from app.models import Album, AlbumPhoto, Derivative


def attach_album_presentation(db: DBSession, albums: list[Album]) -> None:
    """Attaches photo_count/cover_thumbnail_derivative_id to each Album
    instance so AlbumOut (from_attributes=True) can serialize them without an
    extra round-trip per album. Shared between the /albums and /photos
    routers (the latter for a photo's "which albums is this in" list)."""
    album_ids = [a.id for a in albums]
    if not album_ids:
        return

    count_map = dict(
        db.query(AlbumPhoto.album_id, func.count(AlbumPhoto.photo_id))
        .filter(AlbumPhoto.album_id.in_(album_ids))
        .group_by(AlbumPhoto.album_id)
        .all()
    )

    first_photo_map: dict[int, int] = {}
    rows = (
        db.query(AlbumPhoto.album_id, AlbumPhoto.photo_id)
        .filter(AlbumPhoto.album_id.in_(album_ids))
        .order_by(AlbumPhoto.album_id, AlbumPhoto.position)
        .all()
    )
    for album_id, photo_id in rows:
        first_photo_map.setdefault(album_id, photo_id)

    cover_photo_ids = {
        (album.cover_photo_id or first_photo_map.get(album.id))
        for album in albums
        if album.cover_photo_id or first_photo_map.get(album.id)
    }
    thumb_map = {}
    if cover_photo_ids:
        thumb_map = dict(
            db.query(Derivative.photo_id, Derivative.id)
            .filter(Derivative.photo_id.in_(cover_photo_ids), Derivative.kind == "thumbnail")
            .all()
        )

    for album in albums:
        album.photo_count = count_map.get(album.id, 0)
        cover_id = album.cover_photo_id or first_photo_map.get(album.id)
        album.cover_thumbnail_derivative_id = thumb_map.get(cover_id) if cover_id else None
