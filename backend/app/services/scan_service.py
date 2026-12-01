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
from app.logging_setup import get_logger
from app.models import LibraryRoot, Photo
from app.services import exif_service
from app.services.activity import record_ingest
from app.services.conversion_service import set_processing_state
from app.services.error_hints import describe_error

logger = get_logger(__name__)

_IGNORED_REASON = 'hidden files (like macOS "._" metadata files) aren\'t photos'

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


class _ScanContext(Protocol):
    job_id: int

    @property
    def trigger(self) -> str: ...
    def mark_partial(self) -> None: ...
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
            ("moved", "moved"),
            ("unchanged", "unchanged"),
            ("failed", "unreadable"),
            ("missing", "missing"),
            ("ignored", "ignored"),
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
    db: DBSession, root: LibraryRoot, ctx: _ScanContext | None = None
) -> list[int]:
    """Walks a read-only library root, upserting `photos` rows keyed on
    (library_root_id, relative_path). Never deletes rows: a file that
    disappears gets flagged is_missing=True instead, so derivatives/tags/
    albums referencing it survive a temporarily-unmounted drive.

    This is the detect/identify/match part of the import pipeline (stages in
    NOTES.md); each stage is recorded through record_ingest. A file whose
    size and mtime match the last scan is skipped without being re-read.

    Returns the ids of photos newly added or whose content changed this scan
    -- conversion (viewable/thumbnail/preview) is deliberately not done here;
    the caller enqueues it as its own job so it shows up as a separate,
    trackable step rather than being buried inside the scan's log."""

    def log(text: str) -> None:
        if ctx is not None:
            ctx.log(text)

    run_id = ctx.job_id if ctx is not None else None
    trigger = ctx.trigger if ctx is not None else "manual"
    started = time.perf_counter()

    def ingest(stage: str, outcome: str, message: str, **kwargs) -> None:
        record_ingest(db, stage, outcome, message, run_id=run_id, trigger=trigger, **kwargs)

    if not os.path.isdir(root.container_path):
        raise RuntimeError(
            f"Library root path does not exist or is not mounted: {root.container_path}"
        )

    log(f"Scanning {root.container_path} ...")
    # Listing a large or network-mounted root takes a while, and the total
    # isn't known until it's done, so report how many have been found so far.
    all_paths: list[str] = []
    last_progress_at = time.monotonic()
    for path in _iter_image_files(root.container_path):
        all_paths.append(path)
        if ctx is not None and time.monotonic() - last_progress_at >= _PROGRESS_INTERVAL_SECONDS:
            ctx.set_progress(0, 0, f"Looking for photos… {len(all_paths):,} found")
            last_progress_at = time.monotonic()
    total = len(all_paths)
    log(f"Found {total} candidate image file(s).")
    if ctx is not None:
        # The total right away, rather than after the first progress interval.
        ctx.set_progress(0, total)

    photo_ids_to_convert: list[int] = []
    counts: Counter = Counter()
    last_progress_at = time.monotonic()

    existing_by_path = {
        photo.relative_path: photo
        for photo in db.query(Photo).filter(Photo.library_root_id == root.id)
    }
    seen_relative_paths: set[str] = set()
    current_paths = {os.path.relpath(p, root.container_path) for p in all_paths}
    # Tracked files that are gone from disk this scan. A new file with the
    # same content is the same photo moved or renamed, not a new photo.
    vanished_by_hash: dict[str, list[Photo]] = {}
    for relative_path, photo in existing_by_path.items():
        if relative_path not in current_paths and not os.path.exists(
            os.path.join(root.container_path, relative_path)
        ):
            vanished_by_hash.setdefault(photo.file_hash, []).append(photo)
    # New files whose content matches a vanished or missing photo, resolved
    # once every file has been hashed: hash -> [(relative_path, abs_path, stat)].
    possible_moves: dict[str, list[tuple[str, str, os.stat_result]]] = {}

    for index, abs_path in enumerate(all_paths, start=1):
        relative_path = os.path.relpath(abs_path, root.container_path)
        seen_relative_paths.add(relative_path)

        if ctx is not None and time.monotonic() - last_progress_at >= _PROGRESS_INTERVAL_SECONDS:
            db.commit()
            ctx.set_progress(index - 1, total, relative_path)
            last_progress_at = time.monotonic()

        photo = existing_by_path.get(relative_path)
        try:
            stat = os.stat(abs_path)
            if (
                photo is not None
                and photo.size_bytes == stat.st_size
                and photo.source_mtime == stat.st_mtime
            ):
                file_hash = photo.file_hash
            else:
                file_hash = _hash_file(abs_path)
        except OSError as exc:
            log(f"  [skip] {relative_path}: {exc}")
            counts["failed"] += 1
            ingest(
                "detect",
                "failed",
                f"Couldn't read {relative_path}",
                photo=photo,
                item_id=photo.id if photo is not None else relative_path,
                data={"path": relative_path, "resolvedPath": abs_path},
                error=describe_error(exc),
            )
            continue

        if photo is not None and photo.file_hash == file_hash:
            # Unchanged since last scan -- skip re-decoding EXIF, just confirm presence.
            photo.is_missing = False
            photo.source_mtime = stat.st_mtime
            photo.last_seen_at = utcnow()
            counts["unchanged"] += 1
            logger.debug("scan skipped unchanged file", path=relative_path, photoId=photo.id)
        elif photo is None and _move_candidates(db, vanished_by_hash, file_hash):
            possible_moves.setdefault(file_hash, []).append((relative_path, abs_path, stat))
        else:
            photo = _import_file(
                db, ingest, root, photo, relative_path, abs_path, file_hash, stat, trigger, counts
            )
            existing_by_path[relative_path] = photo
            photo_ids_to_convert.append(photo.id)

        if index % _COMMIT_EVERY == 0:
            db.commit()
            if ctx is not None:
                ctx.set_progress(index, total, relative_path)
                last_progress_at = time.monotonic()

    db.commit()

    for file_hash, new_files in possible_moves.items():
        candidates = _move_candidates(db, vanished_by_hash, file_hash)
        if len(candidates) == 1 and len(new_files) == 1:
            moved = candidates[0]
            relative_path, abs_path, stat = new_files[0]
            _record_move(db, ingest, root, moved, relative_path, stat, existing_by_path)
            counts["moved"] += 1
            continue
        # More than one old or new file with this content: guessing which
        # moved where could attach tags and edits to the wrong photo.
        for relative_path, abs_path, stat in new_files:
            photo = _import_file(
                db, ingest, root, None, relative_path, abs_path, file_hash, stat, trigger, counts
            )
            existing_by_path[relative_path] = photo
            photo_ids_to_convert.append(photo.id)
            ingest(
                "match",
                "skipped",
                f"Not treated as a move: {len(candidates)} missing photo(s) and"
                f" {len(new_files)} new file(s) share this content, so it's ambiguous",
                photo=photo,
                data={
                    "rule": "sha256",
                    "candidates": [c.id for c in candidates],
                    "newPaths": [path for path, _, _ in new_files],
                },
            )
    db.commit()

    for relative_path, photo in existing_by_path.items():
        if relative_path in seen_relative_paths or photo.is_missing:
            continue
        photo.is_missing = True
        abs_path = os.path.join(root.container_path, relative_path)
        if os.path.exists(abs_path):
            # Still on disk, so the file filter now excludes it (e.g. a macOS
            # "._" file imported before hidden files were skipped).
            counts["ignored"] += 1
            set_processing_state(photo, "ignored", None, _IGNORED_REASON)
            ingest(
                "detect",
                "skipped",
                f"Ignored {relative_path}: {_IGNORED_REASON}",
                photo=photo,
                data={"reconcile": "ignored", "path": relative_path},
            )
        else:
            counts["missing"] += 1
            ingest(
                "detect",
                "skipped",
                f"{relative_path} is no longer in the library folder; marked missing",
                photo=photo,
                data={"reconcile": "missing", "path": relative_path},
            )
    db.commit()
    if counts["missing"]:
        log(f"{counts['missing']} previously seen file(s) no longer found; flagged as missing.")
    if counts["ignored"]:
        log(f"{counts['ignored']} previously imported file(s) are now ignored.")

    root.photo_count = _count_photos(db, root.id)
    root.last_scan_at = utcnow()
    db.commit()

    if ctx is not None:
        ctx.set_progress(total, total)
    log(f"Scan complete: {len(seen_relative_paths)} file(s) seen.")
    if photo_ids_to_convert:
        log(f"Found {len(photo_ids_to_convert)} new/changed photo(s).")
    summary = summarize_scan(counts)
    if ctx is not None:
        ctx.set_summary(summary)
        if counts["failed"]:
            ctx.mark_partial()

    did_something = any(
        counts[k] for k in ("new", "updated", "moved", "missing", "ignored", "failed")
    )
    if trigger == "manual" or did_something:
        ingest(
            "summary",
            "partial" if counts["failed"] else "ok",
            f"Scanned {root.label}: {summary}",
            item_id=None,
            data={
                "libraryRootId": root.id,
                "counts": dict(counts),
                "durationMs": round((time.perf_counter() - started) * 1000, 1),
            },
        )

    return photo_ids_to_convert


def _count_photos(db: DBSession, root_id: int) -> int:
    return db.query(Photo).filter(Photo.library_root_id == root_id, ~Photo.is_missing).count()


def _move_candidates(
    db: DBSession, vanished_by_hash: dict[str, list[Photo]], file_hash: str
) -> list[Photo]:
    """Photos a new file with this content could have moved from: tracked
    files gone from this root this scan, plus photos already flagged missing
    in any root (a move between library roots, or one older than the last
    scan)."""
    candidates = {photo.id: photo for photo in vanished_by_hash.get(file_hash, [])}
    for photo in db.query(Photo).filter(Photo.file_hash == file_hash, Photo.is_missing):
        candidates.setdefault(photo.id, photo)
    return list(candidates.values())


def _record_move(
    db: DBSession,
    ingest,
    root: LibraryRoot,
    photo: Photo,
    relative_path: str,
    stat: os.stat_result,
    existing_by_path: dict[str, Photo],
) -> None:
    """Points an existing photo at its new path, so its tags, people, edits,
    copies and albums come along. Same content, so nothing is re-converted."""
    old_path = photo.relative_path
    old_root_id = photo.library_root_id
    if old_root_id == root.id:
        existing_by_path.pop(old_path, None)
    photo.previous_relative_path = old_path if old_root_id == root.id else None
    photo.library_root_id = root.id
    photo.relative_path = relative_path
    photo.size_bytes = stat.st_size
    photo.source_mtime = stat.st_mtime
    photo.is_missing = False
    photo.last_seen_at = utcnow()
    existing_by_path[relative_path] = photo
    if old_root_id != root.id:
        old_root = db.get(LibraryRoot, old_root_id)
        if old_root is not None:
            db.flush()
            old_root.photo_count = _count_photos(db, old_root_id)
    ingest(
        "match",
        "ok",
        f"Moved from {old_path} to {relative_path} (same content, sha256 match);"
        " kept its details, edits and albums",
        photo=photo,
        data={
            "rule": "sha256",
            "movedFrom": old_path,
            "movedTo": relative_path,
            "fromLibraryRootId": old_root_id,
        },
    )


def _import_file(
    db: DBSession,
    ingest,
    root: LibraryRoot,
    photo: Photo | None,
    relative_path: str,
    abs_path: str,
    file_hash: str,
    stat: os.stat_result,
    trigger: str,
    counts: Counter,
) -> Photo:
    """Adds a new file, or re-reads one whose content changed, and marks it
    pending conversion."""
    is_new = photo is None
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
            source_mtime=stat.st_mtime,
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
        db.flush()  # assign photo.id so the caller can queue it for conversion
        counts["new"] += 1
    else:
        photo.file_hash = file_hash
        photo.size_bytes = stat.st_size
        photo.source_mtime = stat.st_mtime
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
    _record_new_or_changed(db, ingest, root, photo, abs_path, is_new, capture_date, exif, trigger)
    return photo


def _record_new_or_changed(
    db: DBSession,
    ingest,
    root: LibraryRoot,
    photo: Photo,
    abs_path: str,
    is_new: bool,
    capture_date: datetime | None,
    exif: dict,
    trigger: str,
) -> None:
    """The detect, identify and match entries for one new or changed file."""
    if trigger == "manual":
        # Scheduled runs only report detection in the run summary.
        ingest(
            "detect",
            "ok",
            f"Found {'new' if is_new else 'changed'} file {photo.relative_path}",
            photo=photo,
            data={
                "sourceType": "library_root",
                "path": photo.relative_path,
                "resolvedPath": abs_path,
                "libraryRoot": root.root_key,
            },
        )
    else:
        logger.debug("scan detected file", path=photo.relative_path, photoId=photo.id)

    if capture_date is None:
        ingest(
            "identify",
            "ok",
            "No date taken in the metadata; using the file's modified time instead",
            photo=photo,
            data={
                "fieldsMissing": ["capture_date"],
                "fallback": "file_mtime",
                "metadataRead": bool(exif),
            },
        )

    duplicate = (
        db.query(Photo)
        .filter(Photo.file_hash == photo.file_hash, Photo.id != photo.id, ~Photo.is_missing)
        .order_by(Photo.id)
        .first()
    )
    if duplicate is not None:
        message = (
            f"Same content as photo #{duplicate.id} ({duplicate.relative_path}, sha256 match);"
            " kept as its own photo because the path differs"
        )
        data = {"rule": "sha256", "duplicateOf": duplicate.id}
    elif is_new:
        message = "New photo (no existing photo with this path or content)"
        data = {"rule": "path+sha256"}
    else:
        message = "Content changed since the last scan (sha256 differs); importing again"
        data = {"rule": "path"}
    ingest("match", "ok", message, photo=photo, data=data)
