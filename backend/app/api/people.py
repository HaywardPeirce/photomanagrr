from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

from app.db.session import get_db
from app.models import Album, AlbumPhoto, Person, Photo, PhotoPerson
from app.schemas.person import PersonDetailOut, PersonOut
from app.services import metadata_service
from app.services.activity import record_activity

router = APIRouter(prefix="/people", tags=["people"])


class PersonCreateRequest(BaseModel):
    name: str
    notes: str | None = None


class PersonUpdateRequest(BaseModel):
    name: str | None = None
    notes: str | None = None


class PersonMergeRequest(BaseModel):
    target_person_id: int


@router.get("", response_model=list[PersonOut])
def list_people(db: DBSession = Depends(get_db)) -> list[Person]:
    return db.query(Person).filter(Person.merged_into_id.is_(None)).order_by(Person.name).all()


@router.post("", response_model=PersonOut)
def create_person(payload: PersonCreateRequest, db: DBSession = Depends(get_db)) -> Person:
    person = Person(name=payload.name, notes=payload.notes)
    db.add(person)
    db.commit()
    db.refresh(person)
    record_activity(db, "person_created", f"Added {person.name}", entity=("person", person.id))
    return person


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
    return {
        "id": person.id,
        "name": person.name,
        "notes": person.notes,
        "photo_count": photo_count,
        "albums": albums,
    }


@router.patch("/{person_id}", response_model=PersonOut)
def update_person(
    person_id: int, payload: PersonUpdateRequest, db: DBSession = Depends(get_db)
) -> Person:
    person = db.get(Person, person_id)
    if person is None:
        raise HTTPException(status_code=404, detail="Person not found")
    data = payload.model_dump(exclude_unset=True)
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
        message = (
            f"Renamed {changes['name']['from']} to {person.name}"
            if "name" in changes
            else f"Changed {person.name}'s notes"
        )
        record_activity(
            db, "person_updated", message, entity=("person", person.id), data={"changes": changes}
        )
        if "name" in changes:
            metadata_service.queue_sync(db, _photo_ids_of(db, person.id))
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
    return target


def _photo_ids_of(db: DBSession, person_id: int) -> list[int]:
    return [
        photo_id
        for (photo_id,) in db.query(PhotoPerson.photo_id).filter(PhotoPerson.person_id == person_id)
    ]
