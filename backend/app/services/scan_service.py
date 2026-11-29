import hashlib
import json
import os
import time
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy.orm import Session as DBSession

from app.db.utcnow import utcnow
from app.models import LibraryRoot, Photo
from app.services import exif_service
from app.services.conversion_service import set_processing_state

SUPPORTED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".heic",
    ".heif",
    ".tif",
    ".tiff",
    ".dng",
    ".cr2",
    ".nef",
    ".arw",
}

_HASH_CHUNK_SIZE = 1024 * 1024
_COMMIT_EVERY = 50
# Large TIFF scans can take seconds per file to hash, so progress is also
# pushed on a timer rather than only every _COMMIT_EVERY files.
_PROGRESS_INTERVAL_SECONDS = 1.0


class _ProgressLogger(Protocol):
    def log(self, text: str) -> None: ...
    def set_progress(self, current: int, total: int, current_item: str | None = None) -> None: ...
    def set_summary(self, summary: str) -> None: ...


def summarize_scan(counts: Counter) -> str:
    """'3 new, 1 updated, 140 unchanged' -- zero counts are left out, except
    that a scan which found nothing at all still says so."""
    parts = [
        f"{counts[key]} {label}"
        for key, label in (
            ("new", "new"),
            ("updated", "updated"),
            ("unchanged", "unchanged"),
            ("skipped", "skipped"),
            ("missing", "missing"),
        )
        if counts[key]
    ]
    return ", ".join(parts) if parts else "No image files found"


def _hash_file(path: str) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(_HASH_CHUNK_SIZE):
            hasher.update(chunk)
    return hasher.hexdigest()


def _iter_image_files(root_path: str) -> Iterator[str]:
    for dirpath, _dirnames, filenames in os.walk(root_path):
        for filename in filenames:
            # Hidden files are never photos -- notably macOS AppleDouble
            # "._IMG_0001.tif" metadata files, which keep the image's extension
            # and would otherwise be imported and then fail to decode.
            if filename.startswith("."):
                continue
            if os.path.splitext(filename)[1].lower() in SUPPORTED_EXTENSIONS:
                yield os.path.join(dirpath, filename)


def scan_library_root(
    db: DBSession, root: LibraryRoot, ctx: _ProgressLogger | None = None
) -> list[int]:
    """Walks a read-only library root, upserting `photos` rows keyed on
    (library_root_id, relative_path). Never deletes rows: a file that
    disappears gets flagged is_missing=True instead, so derivatives/tags/
    albums referencing it survive a temporarily-unmounted drive.

    Returns the ids of photos newly added or whose content changed this scan
    -- conversion (viewable/thumbnail/preview) is deliberately not done here;
    the caller enqueues it as its own job so it shows up as a separate,
    trackable step rather than being buried inside the scan's log."""

    def log(text: str) -> None:
        if ctx is not None:
            ctx.log(text)

    if not os.path.isdir(root.container_path):
        raise RuntimeError(
            f"Library root path does not exist or is not mounted: {root.container_path}"
        )

    log(f"Scanning {root.container_path} ...")
    all_paths = list(_iter_image_files(root.container_path))
    total = len(all_paths)
    log(f"Found {total} candidate image file(s).")

    photo_ids_to_convert: list[int] = []
    counts: Counter = Counter()
    last_progress_at = time.monotonic()

    existing_by_path = {
        photo.relative_path: photo
        for photo in db.query(Photo).filter(Photo.library_root_id == root.id)
    }
    seen_relative_paths: set[str] = set()

    for index, abs_path in enumerate(all_paths, start=1):
        relative_path = os.path.relpath(abs_path, root.container_path)
        seen_relative_paths.add(relative_path)

        if ctx is not None and time.monotonic() - last_progress_at >= _PROGRESS_INTERVAL_SECONDS:
            db.commit()
            ctx.set_progress(index - 1, total, relative_path)
            last_progress_at = time.monotonic()

        try:
            stat = os.stat(abs_path)
            file_hash = _hash_file(abs_path)
        except OSError as exc:
            log(f"  [skip] {relative_path}: {exc}")
            counts["skipped"] += 1
            continue

        photo = existing_by_path.get(relative_path)

        if photo is not None and photo.file_hash == file_hash:
            # Unchanged since last scan -- skip re-decoding EXIF, just confirm presence.
            photo.is_missing = False
            photo.last_seen_at = utcnow()
            counts["unchanged"] += 1
        else:
            exif = exif_service.read_exif(abs_path)
            capture_date = exif_service.parse_capture_date(exif)
            width, height = exif_service.parse_dimensions(exif)
            bit_depth = exif_service.parse_bit_depth(exif)
            image_format = os.path.splitext(abs_path)[1].lstrip(".").upper()
            exif_json = json.dumps(exif)

            if photo is None:
                photo = Photo(
                    library_root_id=root.id,
                    relative_path=relative_path,
                    file_hash=file_hash,
                    size_bytes=stat.st_size,
                    format=image_format,
                    width=width,
                    height=height,
                    bit_depth=bit_depth,
                    capture_date=capture_date
                    or datetime.fromtimestamp(stat.st_mtime, tz=UTC).replace(tzinfo=None),
                    capture_date_source="exif" if capture_date else "file_mtime",
                    exif_json=exif_json,
                )
                db.add(photo)
                db.flush()  # assign photo.id so it can be added to photo_ids_to_convert below
                existing_by_path[relative_path] = photo
                counts["new"] += 1
            else:
                photo.file_hash = file_hash
                photo.size_bytes = stat.st_size
                photo.format = image_format
                photo.width = width
                photo.height = height
                photo.bit_depth = bit_depth
                photo.exif_json = exif_json
                # Only refresh capture_date from EXIF if the user hasn't manually
                # overridden it -- a manual edit must survive re-scans.
                if photo.capture_date_source != "manual" and capture_date is not None:
                    photo.capture_date = capture_date
                photo.is_missing = False
                photo.last_seen_at = utcnow()
                counts["updated"] += 1

            # The scan handler queues these for conversion straight after.
            set_processing_state(photo, "pending", "convert")
            photo_ids_to_convert.append(photo.id)

        if index % _COMMIT_EVERY == 0:
            db.commit()
            if ctx is not None:
                ctx.set_progress(index, total, relative_path)
                last_progress_at = time.monotonic()

    db.commit()

    missing_count = 0
    for relative_path, photo in existing_by_path.items():
        if relative_path not in seen_relative_paths and not photo.is_missing:
            photo.is_missing = True
            missing_count += 1
    db.commit()
    counts["missing"] = missing_count
    if missing_count:
        log(f"{missing_count} previously seen file(s) no longer found; flagged as missing.")

    root.photo_count = (
        db.query(Photo).filter(Photo.library_root_id == root.id, ~Photo.is_missing).count()
    )
    root.last_scan_at = utcnow()
    db.commit()

    if ctx is not None:
        ctx.set_progress(total, total)
    log(f"Scan complete: {len(seen_relative_paths)} file(s) seen, {missing_count} newly missing.")
    if photo_ids_to_convert:
        log(f"Found {len(photo_ids_to_convert)} new/changed photo(s).")
    if ctx is not None:
        ctx.set_summary(summarize_scan(counts))

    return photo_ids_to_convert
