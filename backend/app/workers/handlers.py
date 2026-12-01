"""Registers all background job handlers with the job queue at startup.

Extended incrementally as each job type is implemented: 'scan' (Phase 2),
'convert' (Phase 4), 'edit_render' (Phase 7), 'album_export' (Phase 6),
'thumbnail_regen' / 'purge_derivatives' (Phase 9), 'plex_refresh' (Phase 8),
'import_convert' -- auto-conversion of newly scanned photos, enqueued by
'scan' as its own job so it's independently visible/trackable.
'activity_cleanup' -- prunes old activity rows (queued daily by the scheduler).
'metadata_sync' -- rewrites photo details into existing converted copies.
'folder_album_sync' -- creates albums for new folders and keeps folder
albums' photos in line with their folders; queued after every scan of a
root that has folder album rules.
"""

import asyncio
import time

from app.models import Album, AlbumPhoto, FolderAlbumRule, LibraryRoot, Photo
from app.services import activity as activity_service
from app.services import (
    album_export_service,
    conversion_service,
    edit_service,
    folder_album_service,
    job_queue,
    metadata_service,
    plex_service,
    scan_service,
    settings_service,
    storage_service,
)
from app.services.activity import record_activity, record_ingest
from app.services.error_hints import describe_error
from app.services.plex_service import record_plex_refresh


async def _handle_scan(ctx: job_queue.JobContext) -> None:
    root_id = ctx.job.target_id
    root = ctx.db.get(LibraryRoot, root_id)
    if root is None:
        raise RuntimeError(f"Library root {root_id} not found")
    # exiftool subprocess calls + file hashing are blocking -- run the whole
    # scan in a worker thread so the event loop stays free for other requests.
    try:
        photo_ids = await asyncio.to_thread(scan_service.scan_library_root, ctx.db, root, ctx)
    except Exception:
        # Photos already marked pending won't get a conversion job now.
        ctx.db.rollback()
        for photo in ctx.db.query(Photo).filter(
            Photo.library_root_id == root_id, Photo.processing_status == "pending"
        ):
            conversion_service.set_processing_state(
                photo, "failed", "convert", "The scan failed before this photo was converted."
            )
        ctx.db.commit()
        raise
    if photo_ids:
        app_settings = settings_service.get_app_settings(ctx.db)
        job_queue.enqueue_job(
            ctx.db,
            "import_convert",
            target_type="library_root",
            target_id=root.id,
            params={
                "photo_ids": photo_ids,
                "format": app_settings.default_convert_format,
                "quality": app_settings.default_convert_quality,
            },
            trigger=ctx.trigger,
        )
    # After the conversions (the queue runs jobs in order), so new folder
    # album photos already have copies to link into Plex.
    if folder_album_service.rules_for_root(ctx.db, root.id):
        job_queue.enqueue_job(
            ctx.db,
            "folder_album_sync",
            target_type="library_root",
            target_id=root.id,
            trigger="auto",
        )


async def _handle_import_convert(ctx: job_queue.JobContext) -> None:
    """Converts photos found by a scan (see _handle_scan) -- split into its
    own job rather than done inline during scan so it shows up as a separate,
    trackable step: 'found N new photos' followed by 'converting N new
    photos', instead of conversion being silently buried in the scan log.

    The plan/convert/place/verify/followup part of the import pipeline: the
    whole plan is recorded before anything is converted."""
    params = ctx.params
    photo_ids: list[int] = params.get("photo_ids", [])
    image_format = params.get("format", "JPEG")
    quality = params.get("quality", 90)
    started = time.perf_counter()
    photos = [p for p in (ctx.db.get(Photo, photo_id) for photo_id in photo_ids) if p is not None]
    total = len(photos)

    def ingest(stage: str, outcome: str, message: str, **kwargs) -> None:
        record_ingest(
            ctx.db, stage, outcome, message, run_id=ctx.job_id, trigger=ctx.trigger, **kwargs
        )

    ingest(
        "plan",
        "ok",
        f"Plan: convert {total} photo(s) to {image_format} (quality {quality});"
        " originals stay untouched",
        data={
            "items": [
                {
                    "photoId": photo.id,
                    "source": photo.relative_path,
                    "destination": "derivatives directory",
                    "conversions": [
                        {"kind": "viewable", "format": image_format, "quality": quality},
                        {"kind": "thumbnail", "format": "JPEG"},
                        {"kind": "preview", "format": "JPEG"},
                    ],
                    "original": "kept",
                }
                for photo in photos
            ]
        },
    )

    ctx.log(f"Converting {total} new photo(s)...")
    failures: list[dict] = []
    for index, photo in enumerate(photos, start=1):
        try:
            # Decoding (rawpy/tifffile/Pillow) and encoding are all blocking
            # CPU work -- run in a worker thread so the event loop stays free.
            await asyncio.to_thread(
                conversion_service.convert_to_viewable,
                ctx.db,
                photo,
                image_format,
                quality,
                ctx.job_id,
                ctx.trigger,
            )
        except Exception as exc:  # noqa: BLE001 - one bad photo shouldn't fail the whole batch
            ctx.log(f"  [failed] {photo.relative_path}: {exc}")
            failures.append(
                {"photoId": photo.id, "path": photo.relative_path, "error": describe_error(exc)}
            )
        ctx.set_progress(index, total, photo.relative_path)

    converted = total - len(failures)
    ingest(
        "followup",
        "ok",
        "Originals left untouched (library folders are read-only)",
        data={"step": "originals", "fate": "kept"},
    )
    summary = f"Converted {converted} of {total}" + (
        f", {len(failures)} failed" if failures else ""
    )
    ctx.set_summary(summary)
    if failures:
        ctx.mark_partial()
    ingest(
        "summary",
        "partial" if failures else "ok",
        summary,
        data={
            "counts": {"converted": converted, "failed": len(failures)},
            "failures": failures,
            "durationMs": round((time.perf_counter() - started) * 1000, 1),
        },
    )
    ctx.log("Done.")


async def _handle_convert(ctx: job_queue.JobContext) -> None:
    photo_id = ctx.job.target_id
    photo = ctx.db.get(Photo, photo_id)
    if photo is None:
        raise RuntimeError(f"Photo {photo_id} not found")
    params = ctx.params
    image_format = params.get("format", "JPEG")
    quality = params.get("quality", 90)
    ctx.log(f"Converting {photo.relative_path} -> {image_format} (quality {quality})")
    # Decoding (rawpy/tifffile/Pillow) and encoding are all blocking CPU work --
    # run in a worker thread so the event loop stays free for other requests.
    await asyncio.to_thread(
        conversion_service.convert_to_viewable,
        ctx.db,
        photo,
        image_format,
        quality,
        ctx.job_id,
        ctx.trigger,
    )
    # Re-conversion changes which derivative is "current" -- keep any
    # Plex-visible album symlinks for this photo pointed at it.
    await asyncio.to_thread(
        album_export_service.on_derivative_changed, ctx.db, photo_id, ctx.job_id, ctx.trigger
    )
    record_ingest(
        ctx.db,
        "followup",
        "ok",
        "Original left untouched (library folders are read-only)",
        run_id=ctx.job_id,
        trigger=ctx.trigger,
        photo=photo,
        data={"step": "originals", "fate": "kept"},
    )
    ctx.set_summary(f"Converted to {image_format}")
    ctx.log("Done.")


def _run_album_export(ctx: job_queue.JobContext) -> None:
    params = ctx.params
    album_id = params["album_id"]
    op = params["op"]
    album = ctx.db.get(Album, album_id)
    if album is None:
        raise RuntimeError(f"Album {album_id} not found")

    count = 0
    failed: list[dict] = []

    def export(photo_ids: list[int]) -> None:
        # One photo that can't be converted shouldn't stop the rest.
        nonlocal count
        for photo_id in photo_ids:
            album_photo = ctx.db.get(AlbumPhoto, (album_id, photo_id))
            photo = ctx.db.get(Photo, photo_id)
            if album_photo is None or photo is None:
                continue
            try:
                exported = album_export_service.export_photo_to_album(
                    ctx.db, album, album_photo, photo, ctx.job_id, ctx.trigger, ctx.log
                )
            except Exception as exc:  # noqa: BLE001
                ctx.db.rollback()
                ctx.log(f"  [failed] {photo.relative_path}: {exc}")
                failed.append({"photoId": photo_id, "path": photo.relative_path})
                continue
            if exported:
                ctx.log(f"Exported {photo.relative_path}")
                count += 1

    if op == "add":
        export(params.get("photo_ids", []))
        message = f"Added {count} photo file(s) to the Plex album folder"
    elif op == "remove":
        for photo_id in params.get("photo_ids", []):
            album_photo = ctx.db.get(AlbumPhoto, (album_id, photo_id))
            if album_photo is not None:
                album_export_service.unexport_photo_from_album(ctx.db, album_photo)
                ctx.log(f"Removed symlink for photo {photo_id}")
                count += 1
        message = f"Removed {count} photo file(s) from the Plex album folder"
    elif op == "enable_plex":
        export(
            [
                photo_id
                for (photo_id,) in ctx.db.query(AlbumPhoto.photo_id)
                .filter(AlbumPhoto.album_id == album_id)
                .order_by(AlbumPhoto.position)
            ]
        )
        message = f"Created the Plex album folder with {count} photo(s)"
    elif op == "rebuild":
        count, rebuild_failures = album_export_service.rebuild_export(
            ctx.db, album, ctx.job_id, ctx.trigger, ctx.log
        )
        failed.extend(rebuild_failures)
        message = f"Rebuilt the Plex album folders ({count} photo file(s))"
    elif op == "disable_plex":
        album_export_service.unexport_album(ctx.db, album)
        ctx.log(f"Removed Plex-visible export for album '{album.name}'")
        message = "Removed the Plex album folder"
    else:
        raise RuntimeError(f"Unknown album_export op '{op}'")
    if failed:
        message += f"; {len(failed)} couldn't be converted"
        ctx.mark_partial()
    ctx.set_summary(message)
    record_activity(
        ctx.db,
        "album_exported",
        message,
        level="warn" if failed else "info",
        entity=("album", album.id),
        data={"op": op, "photoCount": count, "failures": failed, "runId": ctx.job_id},
    )

    _maybe_refresh_plex(ctx)


def _maybe_refresh_plex(ctx: job_queue.JobContext) -> None:
    """Best-effort: a failed/skipped refresh never fails the export job --
    the files landing on disk is what actually matters, Plex's own periodic
    scan interval is the fallback."""
    app_settings = settings_service.get_app_settings(ctx.db)
    if not app_settings.plex_auto_refresh:
        return
    if not (
        app_settings.plex_base_url and app_settings.plex_token and app_settings.plex_section_id
    ):
        ctx.log("Plex auto-refresh is on but the server isn't fully configured -- skipped.")
        return
    ok = plex_service.refresh_section(
        app_settings.plex_base_url, app_settings.plex_token, app_settings.plex_section_id
    )
    ctx.log("Triggered Plex library refresh." if ok else "Plex library refresh failed (non-fatal).")
    record_plex_refresh(ctx.db, ok, app_settings.plex_section_id, trigger=ctx.trigger)


async def _handle_album_export(ctx: job_queue.JobContext) -> None:
    # Filesystem symlink work + on-demand conversion are blocking.
    await asyncio.to_thread(_run_album_export, ctx)


async def _handle_edit_render(ctx: job_queue.JobContext) -> None:
    photo_id = ctx.job.target_id
    photo = ctx.db.get(Photo, photo_id)
    if photo is None:
        raise RuntimeError(f"Photo {photo_id} not found")
    params = ctx.params
    base_derivative_id = params.get("base_derivative_id")
    ops = params.get("ops", [])
    ctx.log(f"Rendering edit for {photo.relative_path}: {len(ops)} op(s)")
    await asyncio.to_thread(
        edit_service.render_edit, ctx.db, photo, base_derivative_id, ops, ctx.job_id
    )
    await asyncio.to_thread(
        album_export_service.on_derivative_changed, ctx.db, photo_id, ctx.job_id, ctx.trigger
    )
    summary = "Restored version" if not ops else f"Rendered edit ({len(ops)} op(s))"
    ctx.set_summary(summary)
    record_activity(
        ctx.db,
        "photo_edited",
        "Restored an earlier version" if not ops else f"Saved an edit ({len(ops)} change(s))",
        entity=("photo", photo_id),
        data={"ops": [op.get("op") for op in ops], "runId": ctx.job_id},
    )
    ctx.log("Done.")


async def _handle_purge_derivatives(ctx: job_queue.JobContext) -> None:
    removed = await asyncio.to_thread(storage_service.purge_unused_derivatives, ctx.db, ctx)
    ctx.set_summary(f"Deleted {removed} unused file(s)")
    if removed:
        record_activity(
            ctx.db,
            "derivatives_purged",
            f"Deleted {removed} unused file(s) from the derivatives folder",
            data={"count": removed, "runId": ctx.job_id},
        )


async def _handle_thumbnail_regen(ctx: job_queue.JobContext) -> None:
    count = await asyncio.to_thread(storage_service.regenerate_thumbnails, ctx.db, ctx)
    failed = ctx.job.progress_total - count
    summary = f"Regenerated {count} thumbnail(s)" + (f", {failed} failed" if failed > 0 else "")
    ctx.set_summary(summary)
    if failed:
        ctx.mark_partial()
    record_activity(
        ctx.db,
        "thumbnails_regenerated",
        summary,
        level="warn" if failed else "info",
        data={"count": count, "failed": failed, "runId": ctx.job_id},
    )


async def _handle_activity_cleanup(ctx: job_queue.JobContext) -> None:
    app_settings = settings_service.get_app_settings(ctx.db)
    days = app_settings.activity_retention_days
    removed = await asyncio.to_thread(activity_service.prune_activity, ctx.db, days)
    ctx.set_summary(f"Deleted {removed} activity entr{'y' if removed == 1 else 'ies'}")
    # A run that did nothing isn't worth an activity entry.
    if removed:
        record_activity(
            ctx.db,
            "activity_pruned",
            f"Deleted {removed} activity entries older than {days} days",
            data={"count": removed, "retentionDays": days, "runId": ctx.job_id},
        )


def _run_metadata_sync(ctx: job_queue.JobContext) -> None:
    photo_ids: list[int] = ctx.params.get("photo_ids", [])
    total = len(photo_ids)
    changed = 0
    failures: list[dict] = []
    for index, photo_id in enumerate(photo_ids, start=1):
        photo = ctx.db.get(Photo, photo_id)
        if photo is None:
            continue
        try:
            count = metadata_service.sync_photo_metadata(ctx.db, photo)
        except Exception as exc:  # noqa: BLE001 - one bad photo shouldn't fail the batch
            ctx.db.rollback()
            ctx.log(f"  [failed] {photo.relative_path}: {exc}")
            failures.append({"photoId": photo_id, "path": photo.relative_path, "error": str(exc)})
            continue
        if count:
            changed += count
            # The file path changed, so Plex album links need repointing.
            album_export_service.on_derivative_changed(
                ctx.db, photo_id, job_id=ctx.job_id, trigger=ctx.trigger
            )
        ctx.set_progress(index, total, photo.relative_path)

    summary = f"Updated {changed} converted cop{'y' if changed == 1 else 'ies'}" + (
        f", {len(failures)} photo(s) failed" if failures else ""
    )
    ctx.set_summary(summary)
    if failures:
        ctx.mark_partial()
    if changed or failures:
        record_activity(
            ctx.db,
            "metadata_written",
            summary,
            level="warn" if failures else "info",
            entity=("photo", photo_ids[0]) if total == 1 else None,
            data={"photoIds": photo_ids, "failures": failures, "runId": ctx.job_id},
        )


async def _handle_metadata_sync(ctx: job_queue.JobContext) -> None:
    # exiftool subprocesses and file writes are blocking.
    await asyncio.to_thread(_run_metadata_sync, ctx)


def _run_folder_album_sync(ctx: job_queue.JobContext) -> None:
    if ctx.job.target_type == "folder_album_rule":
        rule = ctx.db.get(FolderAlbumRule, ctx.job.target_id)
        rules = [rule] if rule is not None else []
    elif ctx.job.target_type == "library_root":
        rules = folder_album_service.rules_for_root(ctx.db, ctx.job.target_id)
    else:
        rules = ctx.db.query(FolderAlbumRule).order_by(FolderAlbumRule.id).all()
    result = folder_album_service.sync(ctx.db, rules, ctx.job_id, ctx.trigger, ctx.log)
    summary = result.summary()
    ctx.set_summary(summary)
    if result.failures:
        ctx.mark_partial()
    did_something = result.albums_created or result.photos_added or result.photos_removed
    if did_something or result.failures or ctx.trigger == "manual":
        record_activity(
            ctx.db,
            "folder_albums_synced",
            f"Synced folder albums: {summary}",
            level="warn" if result.failures else "info",
            data={
                "ruleIds": [rule.id for rule in rules],
                "albumsCreated": result.albums_created,
                "photosAdded": result.photos_added,
                "photosRemoved": result.photos_removed,
                "failures": result.failures,
                "runId": ctx.job_id,
            },
        )
    if result.plex_changed:
        _maybe_refresh_plex(ctx)


async def _handle_folder_album_sync(ctx: job_queue.JobContext) -> None:
    # Folder walks, symlink writes and on-demand conversion are blocking.
    await asyncio.to_thread(_run_folder_album_sync, ctx)


def register_all() -> None:
    job_queue.register_handler("scan", _handle_scan)
    job_queue.register_handler("import_convert", _handle_import_convert)
    job_queue.register_handler("convert", _handle_convert)
    job_queue.register_handler("album_export", _handle_album_export)
    job_queue.register_handler("edit_render", _handle_edit_render)
    job_queue.register_handler("purge_derivatives", _handle_purge_derivatives)
    job_queue.register_handler("thumbnail_regen", _handle_thumbnail_regen)
    job_queue.register_handler("activity_cleanup", _handle_activity_cleanup)
    job_queue.register_handler("metadata_sync", _handle_metadata_sync)
    job_queue.register_handler("folder_album_sync", _handle_folder_album_sync)
