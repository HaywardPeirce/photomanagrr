"""Profile pictures: a person's face box on one of their photos, cut out of
the photo as it currently looks."""

import hashlib
import io

from PIL import Image
from sqlalchemy.orm import Session as DBSession

from app.models import Derivative, Person, Photo, PhotoPerson
from app.services import conversion_service, derivative_storage, face_regions

FACE_SIZE = 256
# Room around the drawn box, so the picture isn't cropped tight to the face.
_PADDING = 1.4


def faces_of(db: DBSession, person_id: int) -> list[PhotoPerson]:
    """Every tag of this person with a face box that shows on the photo's
    current version (a crop can cut one off), first drawn first."""
    tagged = (
        db.query(PhotoPerson)
        .join(Photo, Photo.id == PhotoPerson.photo_id)
        .filter(
            PhotoPerson.person_id == person_id,
            PhotoPerson.region_x.is_not(None),
            Photo.processing_status != "ignored",
        )
        .order_by(PhotoPerson.region_set_at, PhotoPerson.photo_id)
        .all()
    )
    return [face for face in tagged if face_regions.region_on_current(db, face) is not None]


def profile_face(db: DBSession, person: Person) -> PhotoPerson | None:
    """The face box used as the person's profile picture: the one on the
    photo they picked, or else the first one drawn for them."""
    faces = faces_of(db, person.id)
    if person.profile_photo_id is not None:
        for face in faces:
            if face.photo_id == person.profile_photo_id:
                return face
    return faces[0] if faces else None


def _current_derivative_ids(db: DBSession, photo_ids: list[int]) -> dict[int, int]:
    if not photo_ids:
        return {}
    return dict(
        db.query(Derivative.photo_id, Derivative.id)
        .filter(Derivative.photo_id.in_(photo_ids), Derivative.is_current_viewable)
        .all()
    )


def face_image_url(face: PhotoPerson, current_derivative_id: int | None) -> str:
    """Versioned by the box and the photo's current version, so the browser
    can cache it for good and still sees a moved box or a new edit."""
    key = f"{face.region_x}:{face.region_y}:{face.region_w}:{face.region_h}:{current_derivative_id}"
    version = hashlib.sha1(key.encode()).hexdigest()[:12]
    return f"/api/people/{face.person_id}/faces/{face.photo_id}/image?v={version}"


def face_urls(db: DBSession, faces: list[PhotoPerson]) -> list[str]:
    current = _current_derivative_ids(db, [f.photo_id for f in faces])
    return [face_image_url(face, current.get(face.photo_id)) for face in faces]


def attach_profile_pictures(db: DBSession, people: list[Person]) -> None:
    """Sets a transient profile_picture_url on each Person for PersonOut
    (null when they have no face box anywhere)."""
    faces = {person.id: profile_face(db, person) for person in people}
    current = _current_derivative_ids(db, [f.photo_id for f in faces.values() if f])
    for person in people:
        face = faces[person.id]
        person.profile_picture_url = (
            face_image_url(face, current.get(face.photo_id)) if face else None
        )


def render_face(db: DBSession, face: PhotoPerson) -> bytes:
    """A square JPEG of the face box (with some room around it), cut from
    the preview of the photo as it currently looks -- the version the box
    was drawn on."""
    photo = db.get(Photo, face.photo_id)
    region = face_regions.region_on_current(db, face)
    if region is None:
        raise ValueError("That face box isn't on the photo's current version")
    region_x, region_y, region_w, region_h = region
    preview = conversion_service.ensure_current_preview(db, photo)
    path = derivative_storage.derivative_absolute_path(preview.storage_path)
    with Image.open(path) as im:
        im = im.convert("RGB")
        width, height = im.size
        center_x = (region_x + region_w / 2) * width
        center_y = (region_y + region_h / 2) * height
        side = max(region_w * width, region_h * height) * _PADDING
        side = min(side, width, height)
        # Shift the square back inside the photo rather than shrinking it.
        left = min(max(center_x - side / 2, 0), width - side)
        top = min(max(center_y - side / 2, 0), height - side)
        crop = im.crop((round(left), round(top), round(left + side), round(top + side)))
        crop = crop.resize((FACE_SIZE, FACE_SIZE), Image.LANCZOS)
        buffer = io.BytesIO()
        crop.save(buffer, format="JPEG", quality=88)
    return buffer.getvalue()
