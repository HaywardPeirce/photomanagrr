"""Face boxes are stored against the upright original (see photo_frames);
this reads and writes them for the version being shown."""

from sqlalchemy.orm import Session as DBSession

from app.models import Derivative, Photo, PhotoPerson
from app.services import photo_frames
from app.services.photo_frames import Box

VERSION_KINDS = ("viewable_conversion", "edit_render")


def current_version(db: DBSession, photo_id: int) -> Derivative | None:
    return (
        db.query(Derivative)
        .filter(Derivative.photo_id == photo_id, Derivative.is_current_viewable)
        .first()
    )


def version_steps(db: DBSession, version: Derivative | None) -> list[photo_frames.Step] | None:
    """Steps from the upright original to this version's pixels, following
    its edits back to the version decoded from the original. No version
    yet (nothing converted) means the upright original itself. None when an
    edit can't be mapped (a rotate by an angle that isn't a quarter turn)."""
    chain: list[Derivative] = []
    node = version
    while node is not None:
        chain.append(node)
        node = db.get(Derivative, node.parent_derivative_id) if node.parent_derivative_id else None
    if not chain:
        return []
    root = chain[-1]
    steps = photo_frames.root_steps(root.unapplied_orientation)
    for node in reversed(chain):
        ops = photo_frames.op_steps(node.ops_json)
        if ops is None:
            return None
        steps.extend(ops)
    return steps


def _stored(pairing: PhotoPerson) -> Box | None:
    if pairing.region_x is None:
        return None
    return (pairing.region_x, pairing.region_y, pairing.region_w, pairing.region_h)


def region_on(steps: list[photo_frames.Step] | None, pairing: PhotoPerson) -> Box | None:
    """The pairing's face box on a version, or None if it has no box or
    none of it shows there."""
    box = _stored(pairing)
    if box is None or steps is None:
        return None
    return photo_frames.to_version(box, steps)


def region_on_current(db: DBSession, pairing: PhotoPerson) -> Box | None:
    return region_on(version_steps(db, current_version(db, pairing.photo_id)), pairing)


def store_region(db: DBSession, photo: Photo, pairing: PhotoPerson, box: Box) -> None:
    """Saves a box drawn on the photo's current version, on the original."""
    steps = version_steps(db, current_version(db, photo.id))
    # An unmappable edit is rare; keep the box as drawn rather than lose it.
    stored = photo_frames.from_version(box, steps) if steps is not None else box
    pairing.region_x, pairing.region_y, pairing.region_w, pairing.region_h = stored
