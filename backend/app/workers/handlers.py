"""Registers all background job handlers with the job queue at startup.

Extended incrementally as each job type is implemented: 'scan' (Phase 2),
'convert' (Phase 4), 'edit_render' (Phase 7), 'album_export' (Phase 6),
'thumbnail_regen' / 'purge_derivatives' (Phase 9), 'plex_refresh' (Phase 8),
'import_convert' -- auto-conversion of newly scanned photos, enqueued by
'scan' as its own job so it's independently visible/trackable.
"""

import asyncio

from app.models import Album, AlbumPhoto, LibraryRoot, Photo
from app.services import (
    album_export_service,
    conversion_service,
    edit_service,
    job_queue,
    plex_service,
    scan_service,
    settings_service,
    storage_service,
)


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
        )


async def _handle_import_convert(ctx: job_queue.JobContext) -> None:
    """Converts photos found by a scan (see _handle_scan) -- split into its
    own job rather than done inline during scan so it shows up as a separate,
    trackable step: 'found N new photos' followed by 'converting N new
    photos', instead of conversion being silently buried in the scan log."""
    params = ctx.params
    photo_ids: list[int] = params.get("photo_ids", [])
    image_format = params.get("format", "JPEG")
    quality = params.get("quality", 90)
    total = len(photo_ids)
    failed = 0
    ctx.log(f"Converting {total} new photo(s)...")
    for index, photo_id in enumerate(photo_ids, start=1):
        photo = ctx.db.get(Photo, photo_id)
        if photo is None:
            continue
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
            )
        except Exception as exc:  # noqa: BLE001 - one bad photo shouldn't fail the whole batch
            ctx.log(f"  [failed] {photo.relative_path}: {exc}")
            failed += 1
        ctx.set_progress(index, total, photo.relative_path)
    ctx.set_summary(
        f"Converted {total - failed} of {total}" + (f", {failed} failed" if failed else "")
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
        conversion_service.convert_to_viewable, ctx.db, photo, image_format, quality, ctx.job_id
    )
    # Re-conversion changes which derivative is "current" -- keep any
    # Plex-visible album symlinks for this photo pointed at it.
    await asyncio.to_thread(album_export_service.on_derivative_changed, ctx.db, photo_id)
    ctx.set_summary(f"Converted to {image_format}")
    ctx.log("Done.")


def _run_album_export(ctx: job_queue.JobContext) -> None:
    params = ctx.params
    album_id = params["album_id"]
    op = params["op"]
    album = ctx.db.get(Album, album_id)
    if album is None:
        raise RuntimeError(f"Album {album_id} not found")

    if op == "add":
        for photo_id in params.get("photo_ids", []):
            album_photo = ctx.db.get(AlbumPhoto, (album_id, photo_id))
            photo = ctx.db.get(Photo, photo_id)
            if album_photo is not None and photo is not None:
                album_export_service.export_photo_to_album(ctx.db, album, album_photo, photo)
                ctx.log(f"Exported {photo.relative_path}")
    elif op == "remove":
        for photo_id in params.get("photo_ids", []):
            album_photo = ctx.db.get(AlbumPhoto, (album_id, photo_id))
            if album_photo is not None:
                album_export_service.unexport_photo_from_album(ctx.db, album_photo)
                ctx.log(f"Removed symlink for photo {photo_id}")
    elif op == "enable_plex":
        album_export_service.export_album(ctx.db, album)
        ctx.log(f"Exported all photos in album '{album.name}'")
    elif op == "disable_plex":
        album_export_service.unexport_album(ctx.db, album)
        ctx.log(f"Removed Plex-visible export for album '{album.name}'")
    else:
        raise RuntimeError(f"Unknown album_export op '{op}'")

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
    await asyncio.to_thread(album_export_service.on_derivative_changed, ctx.db, photo_id)
    ctx.set_summary("Restored version" if not ops else f"Rendered edit ({len(ops)} op(s))")
    ctx.log("Done.")


async def _handle_purge_derivatives(ctx: job_queue.JobContext) -> None:
    removed = await asyncio.to_thread(storage_service.purge_unused_derivatives, ctx.db, ctx)
    ctx.set_summary(f"Purged {removed} unused derivative(s)")
    ctx.log(f"Purged {removed} unused derivative(s).")


async def _handle_thumbnail_regen(ctx: job_queue.JobContext) -> None:
    count = await asyncio.to_thread(storage_service.regenerate_thumbnails, ctx.db, ctx)
    failed = ctx.job.progress_total - count
    ctx.set_summary(
        f"Regenerated {count} thumbnail(s)" + (f", {failed} failed" if failed > 0 else "")
    )


def register_all() -> None:
    job_queue.register_handler("scan", _handle_scan)
    job_queue.register_handler("import_convert", _handle_import_convert)
    job_queue.register_handler("convert", _handle_convert)
    job_queue.register_handler("album_export", _handle_album_export)
    job_queue.register_handler("edit_render", _handle_edit_render)
    job_queue.register_handler("purge_derivatives", _handle_purge_derivatives)
    job_queue.register_handler("thumbnail_regen", _handle_thumbnail_regen)
