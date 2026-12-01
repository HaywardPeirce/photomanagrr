from datetime import date, datetime

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.orm import Session as DBSession

from app.db.session import get_db
from app.db.utcnow import utcnow
from app.models import Album, AlbumPhoto, Derivative, Job, Person, Photo, PhotoPerson, Tag
from app.schemas.album import AlbumOut
from app.schemas.convert import BulkConvertRequest, ConvertRequest
from app.schemas.derivative import DerivativeOut
from app.schemas.edit import EditRequest
from app.schemas.job import JobOut
from app.schemas.photo import (
    BulkTagRequest,
    PhotoDetailOut,
    PhotoListResponse,
    PhotoUpdateRequest,
    RegionIn,
)
from app.services import (
    conversion_service,
    face_regions,
    job_queue,
    metadata_service,
    settings_service,
)
from app.services.activity import record_activity

# Photo fields that are written into converted copies' metadata.
_EMBEDDED_FIELDS = {
    "capture_date",
    "location_city",
    "location_country",
    "location_lat",
    "location_lng",
    "notes",
}
from app.services.album_presentation import attach_album_presentation
from app.services.photo_presentation import (
    apply_photo_filters,
    apply_photo_sort,
    attach_derivative_ids,
    attach_people,
)

router = APIRouter(prefix="/photos", tags=["photos"])


def _get_photo_or_404(db: DBSession, photo_id: int) -> Photo:
    photo = db.get(Photo, photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="Photo not found")
    return photo


@router.get("", response_model=PhotoListResponse)
def list_photos(
    library_root_id: int | None = None,
    q: str | None = None,
    format: str | None = None,
    from_: date | None = Query(None, alias="from"),
    to: date | None = None,
    person: list[int] | None = Query(None),
    together: bool = False,
    tag: str | None = None,
    location: str | None = None,
    sort: str | None = None,
    include_missing: bool = True,
    page: int = Query(1, ge=1),
    page_size: int = Query(60, ge=1, le=500),
    db: DBSession = Depends(get_db),
) -> dict:
    query = db.query(Photo)
    if library_root_id is not None:
        query = query.filter(Photo.library_root_id == library_root_id)
    # Photos whose original is gone stay visible (flagged in the UI); files
    # the scan now ignores never show.
    query = query.filter(Photo.processing_status != "ignored")
    if not include_missing:
        query = query.filter(~Photo.is_missing)
    query = apply_photo_filters(
        query,
        db=db,
        q=q,
        format=format,
        from_=datetime.combine(from_, datetime.min.time()) if from_ is not None else None,
        to=datetime.combine(to, datetime.max.time()) if to is not None else None,
        person=person,
        together=together,
        tag=tag,
        location=location,
    )

    total = query.count()
    items = apply_photo_sort(query, sort).offset((page - 1) * page_size).limit(page_size).all()
    attach_derivative_ids(db, items)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/bulk/convert", response_model=list[JobOut])
def bulk_convert_photos(payload: BulkConvertRequest, db: DBSession = Depends(get_db)) -> list[Job]:
    app_settings = settings_service.get_app_settings(db)
    image_format = (payload.format or app_settings.default_convert_format).upper()
    quality = payload.quality or app_settings.default_convert_quality
    jobs = []
    for photo_id in payload.photo_ids:
        photo = db.get(Photo, photo_id)
        if photo is None:
            continue
        jobs.append(
            job_queue.enqueue_job(
                db,
                "convert",
                target_type="photo",
                target_id=photo.id,
                params={"format": image_format, "quality": quality},
            )
        )
    return jobs


@router.post("/bulk/tag")
def bulk_tag_photos(payload: BulkTagRequest, db: DBSession = Depends(get_db)) -> dict:
    photos = db.query(Photo).filter(Photo.id.in_(payload.photo_ids)).all()

    tag_cache: dict[str, Tag] = {}

    def get_or_create_tag(name: str) -> Tag:
        if name in tag_cache:
            return tag_cache[name]
        tag = db.query(Tag).filter(Tag.name == name).first()
        if tag is None:
            tag = Tag(name=name)
            db.add(tag)
            db.flush()
        tag_cache[name] = tag
        return tag

    tags_to_add = [get_or_create_tag(name) for name in payload.add_tags]
    tag_names_to_remove = set(payload.remove_tags)
    people_to_add = (
        db.query(Person).filter(Person.id.in_(payload.add_people)).all()
        if payload.add_people
        else []
    )
    person_ids_to_remove = set(payload.remove_people)

    for photo in photos:
        for new_tag in tags_to_add:
            if new_tag not in photo.tags:
                photo.tags.append(new_tag)
        if tag_names_to_remove:
            photo.tags = [t for t in photo.tags if t.name not in tag_names_to_remove]
        for new_person in people_to_add:
            if db.get(PhotoPerson, (photo.id, new_person.id)) is None:
                db.add(PhotoPerson(photo_id=photo.id, person_id=new_person.id))
        if person_ids_to_remove:
            db.query(PhotoPerson).filter(
                PhotoPerson.photo_id == photo.id,
                PhotoPerson.person_id.in_(person_ids_to_remove),
            ).delete(synchronize_session=False)
        if payload.location_city is not None:
            photo.location_city = payload.location_city
        if payload.location_country is not None:
            photo.location_country = payload.location_country
        if payload.location_lat is not None:
            photo.location_lat = payload.location_lat
        if payload.location_lng is not None:
            photo.location_lng = payload.location_lng
        if payload.notes_append:
            photo.notes = (
                f"{photo.notes}\n{payload.notes_append}" if photo.notes else payload.notes_append
            )

    db.commit()
    if photos:
        _record_bulk_edit(db, payload, [p.id for p in photos], people_to_add)
        metadata_service.queue_sync(db, [p.id for p in photos])
    return {"updated": len(photos)}


def _record_bulk_edit(
    db: DBSession, payload: BulkTagRequest, photo_ids: list[int], people_added: list[Person]
) -> None:
    parts = []
    if payload.add_tags:
        parts.append(f"added tags {', '.join(payload.add_tags)}")
    if payload.remove_tags:
        parts.append(f"removed tags {', '.join(payload.remove_tags)}")
    if people_added:
        parts.append(f"tagged {', '.join(p.name for p in people_added)}")
    if payload.remove_people:
        parts.append(f"untagged {len(payload.remove_people)} person(s)")
    if any(
        v is not None
        for v in (
            payload.location_city,
            payload.location_country,
            payload.location_lat,
            payload.location_lng,
        )
    ):
        parts.append("set the location")
    if payload.notes_append:
        parts.append("added a note")
    if not parts:
        return
    action = "photo_tagged" if payload.add_tags or payload.remove_tags else "photo_updated"
    record_activity(
        db,
        action,
        f"{len(photo_ids)} photo(s): " + "; ".join(parts),
        data={
            "photoIds": photo_ids,
            "personIds": [p.id for p in people_added] + list(payload.remove_people),
            "addTags": payload.add_tags,
            "removeTags": payload.remove_tags,
        },
    )


@router.get("/{photo_id}", response_model=PhotoDetailOut)
def get_photo(photo_id: int, db: DBSession = Depends(get_db)) -> Photo:
    photo = _get_photo_or_404(db, photo_id)
    attach_derivative_ids(db, [photo])
    attach_people(db, [photo])
    return photo


@router.patch("/{photo_id}", response_model=PhotoDetailOut)
def update_photo(
    photo_id: int, payload: PhotoUpdateRequest, db: DBSession = Depends(get_db)
) -> Photo:
    photo = _get_photo_or_404(db, photo_id)
    data = payload.model_dump(exclude_unset=True)
    changes = {
        field: {"from": getattr(photo, field), "to": value}
        for field, value in data.items()
        if getattr(photo, field) != value
    }
    if "capture_date" in data:
        photo.capture_date_source = "manual"
    for field, value in data.items():
        setattr(photo, field, value)
    db.commit()
    db.refresh(photo)
    if changes:
        labels = ", ".join(field.replace("_", " ") for field in changes)
        record_activity(
            db,
            "photo_updated",
            f"Changed {labels}",
            entity=("photo", photo.id),
            data={"changes": changes},
        )
        if changes.keys() & _EMBEDDED_FIELDS:
            metadata_service.queue_sync(db, [photo.id])
    attach_derivative_ids(db, [photo])
    attach_people(db, [photo])
    return photo


@router.post("/{photo_id}/convert", response_model=JobOut)
def convert_photo(photo_id: int, payload: ConvertRequest, db: DBSession = Depends(get_db)) -> Job:
    photo = _get_photo_or_404(db, photo_id)
    app_settings = settings_service.get_app_settings(db)
    image_format = (payload.format or app_settings.default_convert_format).upper()
    quality = payload.quality or app_settings.default_convert_quality
    return job_queue.enqueue_job(
        db,
        "convert",
        target_type="photo",
        target_id=photo.id,
        params={"format": image_format, "quality": quality},
    )


@router.post("/{photo_id}/tags/{tag_name}", response_model=PhotoDetailOut)
def add_tag_to_photo(photo_id: int, tag_name: str, db: DBSession = Depends(get_db)) -> Photo:
    photo = _get_photo_or_404(db, photo_id)
    tag = db.query(Tag).filter(Tag.name == tag_name).first()
    if tag is None:
        tag = Tag(name=tag_name)
        db.add(tag)
        db.flush()
    if tag not in photo.tags:
        photo.tags.append(tag)
        db.commit()
        record_activity(db, "photo_tagged", f'Added tag "{tag_name}"', entity=("photo", photo.id))
    db.refresh(photo)
    attach_derivative_ids(db, [photo])
    attach_people(db, [photo])
    return photo


@router.delete("/{photo_id}/tags/{tag_name}", response_model=PhotoDetailOut)
def remove_tag_from_photo(photo_id: int, tag_name: str, db: DBSession = Depends(get_db)) -> Photo:
    photo = _get_photo_or_404(db, photo_id)
    had_tag = any(t.name == tag_name for t in photo.tags)
    photo.tags = [t for t in photo.tags if t.name != tag_name]
    db.commit()
    if had_tag:
        record_activity(
            db, "photo_untagged", f'Removed tag "{tag_name}"', entity=("photo", photo.id)
        )
    db.refresh(photo)
    attach_derivative_ids(db, [photo])
    attach_people(db, [photo])
    return photo


@router.post("/{photo_id}/people/{person_id}", response_model=PhotoDetailOut)
def add_person_to_photo(
    photo_id: int,
    person_id: int,
    region: RegionIn | None = Body(None),
    db: DBSession = Depends(get_db),
) -> Photo:
    """Tags person_id on photo_id, creating the pairing if it doesn't exist
    yet. An optional region body sets/overwrites the drawn face box on that
    same pairing -- so drawing a box for an untagged person tags them and
    places the box in one call."""
    photo = _get_photo_or_404(db, photo_id)
    person = db.get(Person, person_id)
    if person is None:
        raise HTTPException(status_code=404, detail="Person not found")
    pairing = db.get(PhotoPerson, (photo_id, person_id))
    is_new = pairing is None
    if pairing is None:
        pairing = PhotoPerson(photo_id=photo_id, person_id=person_id)
        db.add(pairing)
    if region is not None:
        # Drawn on the current version; stored on the upright original.
        face_regions.store_region(db, photo, pairing, (region.x, region.y, region.w, region.h))
        pairing.region_set_at = utcnow()
    db.commit()
    if is_new or region is not None:
        if is_new:
            message = f"Tagged {person.name}" + (" with a face box" if region else "")
        else:
            message = f"Moved {person.name}'s face box"
        record_activity(
            db,
            "photo_person_added",
            message,
            entity=("photo", photo.id),
            data={"personId": person.id},
        )
        if is_new:
            metadata_service.queue_sync(db, [photo.id])
    attach_derivative_ids(db, [photo])
    attach_people(db, [photo])
    return photo


@router.delete("/{photo_id}/people/{person_id}", response_model=PhotoDetailOut)
def remove_person_from_photo(
    photo_id: int, person_id: int, db: DBSession = Depends(get_db)
) -> Photo:
    photo = _get_photo_or_404(db, photo_id)
    pairing = db.get(PhotoPerson, (photo_id, person_id))
    if pairing is not None:
        db.delete(pairing)
        db.commit()
        person = db.get(Person, person_id)
        record_activity(
            db,
            "photo_person_removed",
            f"Untagged {person.name if person else f'person #{person_id}'}",
            entity=("photo", photo.id),
            data={"personId": person_id},
        )
        metadata_service.queue_sync(db, [photo.id])
    attach_derivative_ids(db, [photo])
    attach_people(db, [photo])
    return photo


@router.delete("/{photo_id}/people/{person_id}/region", response_model=PhotoDetailOut)
def clear_person_region(photo_id: int, person_id: int, db: DBSession = Depends(get_db)) -> Photo:
    """Clears the drawn box but leaves the person tagged -- distinct from
    DELETE /people/{person_id}, which untags entirely (and drops any region
    with it, since the whole pairing row is deleted)."""
    photo = _get_photo_or_404(db, photo_id)
    pairing = db.get(PhotoPerson, (photo_id, person_id))
    if pairing is None:
        raise HTTPException(status_code=404, detail="Person is not tagged on this photo")
    pairing.region_x = pairing.region_y = pairing.region_w = pairing.region_h = None
    pairing.region_set_at = None
    db.commit()
    person = db.get(Person, person_id)
    record_activity(
        db,
        "photo_person_removed",
        f"Removed {person.name if person else f'person #{person_id}'}'s face box",
        entity=("photo", photo.id),
        data={"personId": person_id, "regionOnly": True},
    )
    attach_derivative_ids(db, [photo])
    attach_people(db, [photo])
    return photo


@router.post("/{photo_id}/edit", response_model=JobOut)
def edit_photo(photo_id: int, payload: EditRequest, db: DBSession = Depends(get_db)) -> Job:
    photo = _get_photo_or_404(db, photo_id)
    if payload.base_derivative_id is not None:
        base = db.get(Derivative, payload.base_derivative_id)
        if base is None or base.photo_id != photo.id:
            raise HTTPException(
                status_code=404, detail="base_derivative_id not found for this photo"
            )
    return job_queue.enqueue_job(
        db,
        "edit_render",
        target_type="photo",
        target_id=photo.id,
        params={"base_derivative_id": payload.base_derivative_id, "ops": payload.ops},
    )


@router.get("/{photo_id}/derivatives", response_model=list[DerivativeOut])
def list_photo_derivatives(photo_id: int, db: DBSession = Depends(get_db)) -> list[Derivative]:
    _get_photo_or_404(db, photo_id)
    return (
        db.query(Derivative)
        .filter(Derivative.photo_id == photo_id)
        .order_by(Derivative.created_at)
        .all()
    )


@router.get("/{photo_id}/preview-source", response_model=DerivativeOut)
def get_preview_source(photo_id: int, db: DBSession = Depends(get_db)) -> Derivative:
    photo = _get_photo_or_404(db, photo_id)
    # Edits apply on top of the current version, so preview that version.
    return conversion_service.ensure_current_preview(db, photo)


@router.get("/{photo_id}/albums", response_model=list[AlbumOut])
def list_photo_albums(photo_id: int, db: DBSession = Depends(get_db)) -> list[Album]:
    _get_photo_or_404(db, photo_id)
    albums = (
        db.query(Album)
        .join(AlbumPhoto, AlbumPhoto.album_id == Album.id)
        .filter(AlbumPhoto.photo_id == photo_id)
        .order_by(Album.name)
        .all()
    )
    attach_album_presentation(db, albums)
    return albums
