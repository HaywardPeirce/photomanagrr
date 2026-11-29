"""Writes metadata into converted copies -- never into originals.

Each viewable copy gets the original's own metadata (EXIF, IPTC, XMP, GPS),
then photomanagrr's details on top: date taken, location, notes, and tags and
people as keywords. When those details change later, sync_photo_metadata
rewrites the metadata of the photo's existing copies without re-encoding."""

import json
import os
import subprocess
import tempfile
from collections.abc import Iterable

from sqlalchemy.orm import Session as DBSession

from app.config import get_settings
from app.logging_setup import get_logger
from app.models import Derivative, Person, Photo, PhotoPerson
from app.services import derivative_storage, image_service

logger = get_logger(__name__)

# The viewable lineage; thumbnails and previews are only shown in the app.
VIEWABLE_KINDS = ("viewable_conversion", "edit_render")

# Not copied from the original: the copy is converted to sRGB and gets its
# own profile, is already stored upright, and has its own size.
_EXCLUDED_FROM_COPY = [
    "--ICC_Profile:all",
    "--Orientation",
    "--ThumbnailImage",
    "--PreviewImage",
    "--IFD1:all",
    "--ExifImageWidth",
    "--ExifImageHeight",
    "--ImageWidth",
    "--ImageHeight",
]

# Only these date sources are a real "date taken"; a file-mtime fallback
# (most scans) would be wrong to write as one.
_TRUSTED_DATE_SOURCES = ("exif", "manual")


class MetadataError(RuntimeError):
    pass


def _source_keywords(photo: Photo) -> list[str]:
    """Keywords already in the original, kept alongside photomanagrr's."""
    try:
        exif = json.loads(photo.exif_json) if photo.exif_json else {}
    except ValueError:
        return []
    found: list[str] = []
    for key in ("Keywords", "Subject"):
        value = exif.get(key)
        values = value if isinstance(value, list) else [value] if value else []
        found.extend(str(v) for v in values)
    return found


def _unique(values: Iterable[str]) -> list[str]:
    seen: dict[str, None] = {}
    for value in values:
        if value and value not in seen:
            seen[value] = None
    return list(seen)


def photo_details(db: DBSession, photo: Photo) -> tuple[list[str], list[str]]:
    """(tag names, people names) for a photo."""
    people = (
        db.query(Person.name)
        .join(PhotoPerson, PhotoPerson.person_id == Person.id)
        .filter(PhotoPerson.photo_id == photo.id)
        .order_by(Person.name)
        .all()
    )
    return [tag.name for tag in photo.tags], [name for (name,) in people]


def detail_args(photo: Photo, tags: list[str], people: list[str]) -> list[str]:
    """exiftool assignments for photomanagrr's own details."""
    args = ["-IPTC:CodedCharacterSet=UTF8", "-Orientation="]
    if photo.capture_date is not None and photo.capture_date_source in _TRUSTED_DATE_SOURCES:
        stamp = photo.capture_date.strftime("%Y:%m:%d %H:%M:%S")
        args += [
            f"-EXIF:DateTimeOriginal={stamp}",
            f"-EXIF:CreateDate={stamp}",
            f"-XMP-exif:DateTimeOriginal={stamp}",
            f"-XMP-photoshop:DateCreated={stamp}",
            f"-IPTC:DateCreated={photo.capture_date.strftime('%Y:%m:%d')}",
            f"-IPTC:TimeCreated={photo.capture_date.strftime('%H:%M:%S')}",
        ]
    if photo.location_lat is not None and photo.location_lng is not None:
        lat, lng = photo.location_lat, photo.location_lng
        args += [
            f"-GPSLatitude={abs(lat)}",
            f"-GPSLatitudeRef={'N' if lat >= 0 else 'S'}",
            f"-GPSLongitude={abs(lng)}",
            f"-GPSLongitudeRef={'E' if lng >= 0 else 'W'}",
        ]
    if photo.location_city:
        args += [f"-XMP-photoshop:City={photo.location_city}", f"-IPTC:City={photo.location_city}"]
    if photo.location_country:
        args += [
            f"-XMP-photoshop:Country={photo.location_country}",
            f"-IPTC:Country-PrimaryLocationName={photo.location_country}",
        ]
    if photo.notes:
        args += [
            f"-EXIF:ImageDescription={photo.notes}",
            f"-XMP-dc:Description={photo.notes}",
            f"-IPTC:Caption-Abstract={photo.notes}",
        ]
    keywords = _unique([*_source_keywords(photo), *tags, *people])
    # Assigning a list tag replaces it, so removed tags and people drop out.
    args += ["-XMP-dc:Subject=", "-IPTC:Keywords=", "-XMP-iptcExt:PersonInImage="]
    args += [f"-XMP-dc:Subject={k}" for k in keywords]
    args += [f"-IPTC:Keywords={k}" for k in keywords]
    args += [f"-XMP-iptcExt:PersonInImage={name}" for name in people]
    return args


def _exiftool(args: list[str]) -> None:
    settings = get_settings()
    try:
        subprocess.run(
            [settings.exiftool_path, "-q", "-q", "-m", "-overwrite_original", *args],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        raise MetadataError(exc.stderr.strip() or f"exiftool exited with {exc.returncode}") from exc
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise MetadataError(str(exc)) from exc


def embed_metadata(
    content: bytes,
    ext: str,
    photo: Photo,
    tags: list[str],
    people: list[str],
    source_path: str | None,
) -> bytes:
    """Returns `content` (an encoded copy) with metadata written in. The
    original at source_path is only read. Raises MetadataError."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, f"copy.{ext}")
        with open(path, "wb") as f:
            f.write(content)
        if source_path and os.path.isfile(source_path):
            _exiftool(["-TagsFromFile", source_path, "-all:all", *_EXCLUDED_FROM_COPY, path])
        # Copies made before profiles were embedded at encode time lack one.
        icc_path = os.path.join(tmp, "srgb.icc")
        with open(icc_path, "wb") as f:
            f.write(image_service.SRGB_ICC)
        _exiftool([*detail_args(photo, tags, people), f"-ICC_Profile<={icc_path}", path])
        with open(path, "rb") as f:
            return f.read()


def embed_for_photo(
    db: DBSession, content: bytes, ext: str, photo: Photo, source_path: str | None
) -> tuple[bytes, str | None]:
    """embed_metadata for a new copy, never failing the conversion: on error
    the copy is kept without metadata and the error is returned."""
    tags, people = photo_details(db, photo)
    try:
        return embed_metadata(content, ext, photo, tags, people, source_path), None
    except MetadataError as exc:
        logger.warning("metadata not written", photoId=photo.id, error=str(exc))
        return content, str(exc)


def original_path(db: DBSession, photo: Photo) -> str | None:
    from app.services.conversion_service import absolute_source_path

    try:
        path = absolute_source_path(db, photo)
    except RuntimeError:
        return None
    return path if os.path.isfile(path) else None


def sync_photo_metadata(db: DBSession, photo: Photo) -> int:
    """Rewrites the metadata of every viewable copy of `photo` with its
    current details. Copies are stored by content hash, so each rewrite is a
    new file: the row is pointed at it and the old file removed once nothing
    else uses it. Returns how many copies changed. Raises MetadataError."""
    tags, people = photo_details(db, photo)
    source = original_path(db, photo)
    changed = 0
    derivatives = (
        db.query(Derivative)
        .filter(Derivative.photo_id == photo.id, Derivative.kind.in_(VIEWABLE_KINDS))
        .all()
    )
    for derivative in derivatives:
        old_path = derivative_storage.derivative_absolute_path(derivative.storage_path)
        if not os.path.isfile(old_path):
            continue
        with open(old_path, "rb") as f:
            content = f.read()
        ext = os.path.splitext(old_path)[1].lstrip(".")
        # Without the original, the copy's own metadata is the best source.
        new_content = embed_metadata(content, ext, photo, tags, people, source or old_path)
        new_relative, _digest = derivative_storage.write_derivative(new_content, ext)
        if new_relative == derivative.storage_path:
            continue
        old_relative = derivative.storage_path
        derivative.storage_path = new_relative
        db.commit()
        _remove_if_unused(db, old_relative)
        changed += 1
    return changed


def _remove_if_unused(db: DBSession, relative_path: str) -> None:
    if db.query(Derivative).filter(Derivative.storage_path == relative_path).count():
        return
    try:
        os.remove(derivative_storage.derivative_absolute_path(relative_path))
    except FileNotFoundError:
        pass


def queue_sync(db: DBSession, photo_ids: Iterable[int], trigger: str = "manual") -> None:
    """Queues a metadata_sync job for the photos that have viewable copies."""
    from app.services import job_queue

    ids = sorted(set(photo_ids))
    if not ids:
        return
    with_copies = [
        photo_id
        for (photo_id,) in db.query(Derivative.photo_id)
        .filter(Derivative.photo_id.in_(ids), Derivative.kind.in_(VIEWABLE_KINDS))
        .distinct()
    ]
    if with_copies:
        job_queue.enqueue_job(
            db, "metadata_sync", params={"photo_ids": sorted(with_copies)}, trigger=trigger
        )
