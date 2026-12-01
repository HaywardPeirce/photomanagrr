from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session as DBSession
from sqlalchemy.orm import aliased

from app.db.session import get_db
from app.models import Album, AlbumPhoto, Person, Photo, PhotoPerson
from app.schemas.person import PeopleGraphOut, PersonDetailOut, PersonOut
from app.services import face_regions, metadata_service, people_service
from app.services.activity import record_activity

router = APIRouter(prefix="/people", tags=["people"])


class PersonCreateRequest(BaseModel):
    name: str
    notes: str | None = None


class PersonUpdateRequest(BaseModel):
    name: str | None = None
    notes: str | None = None
    # A photo with their face box on it; null goes back to the first one drawn.
    profile_photo_id: int | None = None


class PersonMergeRequest(BaseModel):
    target_person_id: int


@router.get("", response_model=list[PersonOut])
def list_people(db: DBSession = Depends(get_db)) -> list[Person]:
    people = db.query(Person).filter(Person.merged_into_id.is_(None)).order_by(Person.name).all()
    people_service.attach_profile_pictures(db, people)
    return people


@router.post("", response_model=PersonOut)
def create_person(payload: PersonCreateRequest, db: DBSession = Depends(get_db)) -> Person:
    person = Person(name=payload.name, notes=payload.notes)
    db.add(person)
    db.commit()
    db.refresh(person)
    record_activity(db, "person_created", f"Added {person.name}", entity=("person", person.id))
    people_service.attach_profile_pictures(db, [person])
    return person


@router.get("/graph", response_model=PeopleGraphOut)
def get_people_graph(db: DBSession = Depends(get_db)) -> dict:
    """Everyone, plus a link between each two people tagged in the same
    photos, counting how many. Photos the scan ignores don't count."""
    people = db.query(Person).filter(Person.merged_into_id.is_(None)).order_by(Person.name).all()
    people_service.attach_profile_pictures(db, people)
    photo_counts = dict(
        db.query(PhotoPerson.person_id, func.count())
        .join(Photo, Photo.id == PhotoPerson.photo_id)
        .filter(Photo.processing_status != "ignored")
        .group_by(PhotoPerson.person_id)
        .all()
    )
    a, b = aliased(PhotoPerson), aliased(PhotoPerson)
    links = (
        db.query(a.person_id, b.person_id, func.count())
        .join(b, (b.photo_id == a.photo_id) & (b.person_id > a.person_id))
        .join(Photo, Photo.id == a.photo_id)
        .filter(Photo.processing_status != "ignored")
        .group_by(a.person_id, b.person_id)
        .all()
    )
    return {
        "people": [
            {
                "id": p.id,
                "name": p.name,
                "notes": p.notes,
                "profile_picture_url": p.profile_picture_url,
                "photo_count": photo_counts.get(p.id, 0),
            }
            for p in people
        ],
        "links": [
            {"source": source, "target": target, "photo_count": count}
            for source, target, count in links
        ],
    }


@router.get("/{person_id}", response_model=PersonDetailOut)
def get_person(person_id: int, db: DBSession = Depends(get_db)) -> dict:
    person = db.get(Person, person_id)
    if person is None:
        raise HTTPException(status_code=404, detail="Person not found")

    photo_count = (
        db.query(Photo)
        .join(PhotoPerson, PhotoPerson.photo_id == Photo.id)
        .filter(PhotoPerson.person_id == person_id, Photo.processing_status != "ignored")
        .count()
    )
    albums = (
        db.query(Album)
        .join(AlbumPhoto, AlbumPhoto.album_id == Album.id)
        .join(PhotoPerson, PhotoPerson.photo_id == AlbumPhoto.photo_id)
        .filter(PhotoPerson.person_id == person_id)
        .distinct()
        .order_by(Album.name)
        .all()
    )
    people_service.attach_profile_pictures(db, [person])
    faces = people_service.faces_of(db, person_id)
    return {
        "id": person.id,
        "name": person.name,
        "notes": person.notes,
        "profile_picture_url": person.profile_picture_url,
        "photo_count": photo_count,
        "albums": albums,
        "profile_photo_id": person.profile_photo_id,
        "faces": [
            {"photo_id": face.photo_id, "image_url": url}
            for face, url in zip(faces, people_service.face_urls(db, faces), strict=True)
        ],
    }


@router.get("/{person_id}/faces/{photo_id}/image")
def get_face_image(person_id: int, photo_id: int, db: DBSession = Depends(get_db)) -> Response:
    """The person's face box on that photo, as a square JPEG. Its URL
    carries a version (see people_service.face_image_url), so it's cached
    for good."""
    face = db.get(PhotoPerson, (photo_id, person_id))
    if face is None or face_regions.region_on_current(db, face) is None:
        raise HTTPException(status_code=404, detail="No face box for this person on this photo")
    return Response(
        people_service.render_face(db, face),
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


@router.patch("/{person_id}", response_model=PersonOut)
def update_person(
    person_id: int, payload: PersonUpdateRequest, db: DBSession = Depends(get_db)
) -> Person:
    person = db.get(Person, person_id)
    if person is None:
        raise HTTPException(status_code=404, detail="Person not found")
    data = payload.model_dump(exclude_unset=True)
    if data.get("profile_photo_id") is not None:
        face = db.get(PhotoPerson, (data["profile_photo_id"], person_id))
        if face is None or face_regions.region_on_current(db, face) is None:
            raise HTTPException(
                status_code=400, detail="Pick a photo where their face has a box drawn"
            )
    changes = {
        field: {"from": getattr(person, field), "to": value}
        for field, value in data.items()
        if getattr(person, field) != value
    }
    for field, value in data.items():
        setattr(person, field, value)
    db.commit()
    db.refresh(person)
    if changes:
        if "name" in changes:
            message = f"Renamed {changes['name']['from']} to {person.name}"
        elif "notes" in changes:
            message = f"Changed {person.name}'s notes"
        else:
            message = f"Changed {person.name}'s profile picture"
        record_activity(
            db, "person_updated", message, entity=("person", person.id), data={"changes": changes}
        )
        if "name" in changes:
            metadata_service.queue_sync(db, _photo_ids_of(db, person.id))
    people_service.attach_profile_pictures(db, [person])
    return person


@router.post("/{person_id}/merge", response_model=PersonOut)
def merge_person(
    person_id: int, payload: PersonMergeRequest, db: DBSession = Depends(get_db)
) -> Person:
    """Merges `person_id` into `target_person_id`: every photo tagged with the
    former is re-tagged with the latter, and the former is marked
    merged_into_id so it drops out of the active People list (kept, not
    deleted, for audit). A drawn face region travels with the merge: if the
    target isn't already tagged on that photo, the source's PhotoPerson row
    (region and all) is simply retargeted; if the target is already tagged
    there, its own region wins if it has one, else it adopts the source's."""
    source = db.get(Person, person_id)
    target = db.get(Person, payload.target_person_id)
    if source is None or target is None:
        raise HTTPException(status_code=404, detail="Person not found")
    if source.id == target.id:
        raise HTTPException(status_code=400, detail="Cannot merge a person into themself")

    source_pairings = db.query(PhotoPerson).filter(PhotoPerson.person_id == source.id).all()
    for pairing in source_pairings:
        target_pairing = db.get(PhotoPerson, (pairing.photo_id, target.id))
        if target_pairing is None:
            pairing.person_id = target.id
        else:
            if target_pairing.region_x is None and pairing.region_x is not None:
                target_pairing.region_x, target_pairing.region_y = (
                    pairing.region_x,
                    pairing.region_y,
                )
                target_pairing.region_w, target_pairing.region_h = (
                    pairing.region_w,
                    pairing.region_h,
                )
                target_pairing.region_set_at = pairing.region_set_at
            db.delete(pairing)

    source.merged_into_id = target.id
    db.commit()
    db.refresh(target)
    record_activity(
        db,
        "person_merged",
        f"Merged {source.name} into {target.name} ({len(source_pairings)} photo tag(s) moved)",
        entity=("person", target.id),
        data={"personIds": [source.id], "photoTagsMoved": len(source_pairings)},
    )
    metadata_service.queue_sync(db, _photo_ids_of(db, target.id))
    people_service.attach_profile_pictures(db, [target])
    return target


def _photo_ids_of(db: DBSession, person_id: int) -> list[int]:
    return [
        photo_id
        for (photo_id,) in db.query(PhotoPerson.photo_id).filter(PhotoPerson.person_id == person_id)
    ]
