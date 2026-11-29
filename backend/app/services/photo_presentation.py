from datetime import datetime

from sqlalchemy import or_
from sqlalchemy.orm import Query
from sqlalchemy.orm import Session as DBSession

from app.models import Derivative, Person, Photo, PhotoPerson, Tag


def attach_derivative_ids(db: DBSession, photos: list[Photo]) -> None:
    """Attaches thumbnail_derivative_id/current_derivative_id to each Photo
    instance so PhotoOut (from_attributes=True) can serialize them without the
    caller needing a separate round-trip per photo to find its thumbnail.
    Shared between the /photos and /albums routers."""
    photo_ids = [p.id for p in photos]
    if not photo_ids:
        return
    thumb_map = dict(
        db.query(Derivative.photo_id, Derivative.id)
        .filter(Derivative.photo_id.in_(photo_ids), Derivative.kind == "thumbnail")
        .all()
    )
    current_map = dict(
        db.query(Derivative.photo_id, Derivative.id)
        .filter(Derivative.photo_id.in_(photo_ids), Derivative.is_current_viewable)
        .all()
    )
    for photo in photos:
        photo.thumbnail_derivative_id = thumb_map.get(photo.id)
        photo.current_derivative_id = current_map.get(photo.id)


def attach_people(db: DBSession, photos: list[Photo]) -> None:
    """Attaches a `people` list (Person fields + this photo's region, if any)
    to each Photo instance, same "transient attribute for serialization"
    pattern as attach_derivative_ids -- Photo has no ORM relationship to
    Person since PhotoPerson (unlike photo_tags) carries extra columns and is
    always queried directly, mirroring AlbumPhoto."""
    photo_ids = [p.id for p in photos]
    if not photo_ids:
        return
    rows = (
        db.query(PhotoPerson, Person)
        .join(Person, Person.id == PhotoPerson.person_id)
        .filter(PhotoPerson.photo_id.in_(photo_ids))
        .order_by(Person.name)
        .all()
    )
    by_photo: dict[int, list[dict]] = {}
    for pp, person in rows:
        by_photo.setdefault(pp.photo_id, []).append(
            {
                "id": person.id,
                "name": person.name,
                "notes": person.notes,
                "region_x": pp.region_x,
                "region_y": pp.region_y,
                "region_w": pp.region_w,
                "region_h": pp.region_h,
            }
        )
    for photo in photos:
        photo.people = by_photo.get(photo.id, [])


def apply_photo_filters(
    query: Query,
    *,
    db: DBSession,
    q: str | None = None,
    format: str | None = None,
    from_: datetime | None = None,
    to: datetime | None = None,
    person: list[int] | None = None,
    tag: str | None = None,
    location: str | None = None,
) -> Query:
    """Shared filter logic for /photos and /albums/{id}/photos -- both list
    endpoints back the same PhotoBrowser + FilterDrawer UI, so their filter
    support needs to stay in lockstep or a filter silently no-ops depending
    on whether you're viewing the library or an album."""
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Photo.relative_path.ilike(like), Photo.notes.ilike(like)))
    if format:
        query = query.filter(Photo.format == format.upper())
    if from_ is not None:
        query = query.filter(Photo.capture_date >= from_)
    if to is not None:
        query = query.filter(Photo.capture_date <= to)
    if person:
        query = query.filter(
            Photo.id.in_(db.query(PhotoPerson.photo_id).filter(PhotoPerson.person_id.in_(person)))
        )
    if tag:
        query = query.filter(Photo.tags.any(Tag.name == tag))
    if location:
        like = f"%{location}%"
        query = query.filter(
            or_(Photo.location_city.ilike(like), Photo.location_country.ilike(like))
        )
    return query


def apply_photo_sort(query: Query, sort: str | None) -> Query:
    if sort == "date_asc":
        return query.order_by(Photo.capture_date.asc().nullslast(), Photo.id.asc())
    return query.order_by(Photo.capture_date.desc().nullslast(), Photo.id.desc())
