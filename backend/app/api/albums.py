from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session as DBSession

from app.db.session import get_db
from app.models import Album, AlbumFolder, AlbumPhoto, FolderAlbumRule, Photo
from app.schemas.album import (
    AlbumCombineRequest,
    AlbumCreateRequest,
    AlbumModeRequest,
    AlbumMoveRequest,
    AlbumOut,
    AlbumUpdateRequest,
    BulkAlbumPhotosRequest,
)
from app.schemas.photo import PhotoListResponse
from app.services import album_export_service, album_tree_service, folder_album_service, job_queue
from app.services.activity import record_activity
from app.services.album_presentation import attach_album_presentation
from app.services.photo_presentation import (
    apply_photo_filters,
    apply_photo_sort,
    attach_derivative_ids,
)

router = APIRouter(prefix="/albums", tags=["albums"])

VALID_MODES = {"tool_only", "plex_visible"}


def _get_album_or_404(db: DBSession, album_id: int) -> Album:
    album = db.get(Album, album_id)
    if album is None:
        raise HTTPException(status_code=404, detail="Album not found")
    return album


def _queue_rebuild(db: DBSession, album: Album) -> None:
    """Rewrites the Plex folders at and below `album` after the tree changed
    -- only needed when something there is in Plex."""
    if album_export_service.needs_export_folder(db, album):
        job_queue.enqueue_job(
            db,
            "album_export",
            target_type="album",
            target_id=album.id,
            params={"album_id": album.id, "op": "rebuild"},
        )


def _queue_folder_sync(db: DBSession, album_id: int) -> None:
    """Re-syncs the folder rules feeding an album, e.g. after its removed
    photos were restored."""
    rule_ids = {
        rule_id
        for (rule_id,) in db.query(AlbumFolder.rule_id).filter(AlbumFolder.album_id == album_id)
    }
    for rule_id in sorted(rule_ids):
        if db.get(FolderAlbumRule, rule_id) is not None:
            job_queue.enqueue_job(
                db, "folder_album_sync", target_type="folder_album_rule", target_id=rule_id
            )


def _path_label(album: Album, db: DBSession) -> str:
    """'Slides / 1974 / Roll 1' -- for activity messages."""
    chain = [album, *album_export_service.ancestors(db, album)]
    return " / ".join(a.name for a in reversed(chain))


@router.get("", response_model=list[AlbumOut])
def list_albums(db: DBSession = Depends(get_db)) -> list[Album]:
    albums = db.query(Album).order_by(Album.name).all()
    attach_album_presentation(db, albums)
    return albums


@router.post("", response_model=AlbumOut)
def create_album(payload: AlbumCreateRequest, db: DBSession = Depends(get_db)) -> Album:
    if payload.mode not in VALID_MODES:
        raise HTTPException(status_code=400, detail=f"mode must be one of {VALID_MODES}")
    if payload.parent_id is not None:
        _get_album_or_404(db, payload.parent_id)
    album = Album(name=payload.name, mode=payload.mode, parent_id=payload.parent_id)
    db.add(album)
    db.flush()
    if album.mode == "plex_visible":
        album_export_service.ensure_export_slugs(db, album)
    db.commit()
    db.refresh(album)
    record_activity(
        db,
        "album_created",
        f'Created album "{album.name}"'
        + (" (also a Plex album)" if album.mode == "plex_visible" else ""),
        entity=("album", album.id),
        data={"mode": album.mode},
    )
    attach_album_presentation(db, [album])
    return album


@router.get("/{album_id}", response_model=AlbumOut)
def get_album(album_id: int, db: DBSession = Depends(get_db)) -> Album:
    album = _get_album_or_404(db, album_id)
    attach_album_presentation(db, [album])
    return album


@router.patch("/{album_id}", response_model=AlbumOut)
def update_album(
    album_id: int, payload: AlbumUpdateRequest, db: DBSession = Depends(get_db)
) -> Album:
    # Only name/cover_photo_id are settable here -- mode changes go through
    # /mode (which manages export_slug/symlinks), and export_slug itself is
    # never exposed as writable, which is what makes renames orphan-proof.
    album = _get_album_or_404(db, album_id)
    data = payload.model_dump(exclude_unset=True)
    changes = {
        field: {"from": getattr(album, field), "to": value}
        for field, value in data.items()
        if getattr(album, field) != value
    }
    for field, value in data.items():
        setattr(album, field, value)
    db.commit()
    if "name" in changes:
        album_export_service.rename_export_folder(db, album)
    db.refresh(album)
    if changes:
        if "name" in changes:
            message = f'Renamed album "{changes["name"]["from"]}" to "{album.name}"'
        else:
            message = f'Changed the cover of "{album.name}"'
        record_activity(
            db, "album_updated", message, entity=("album", album.id), data={"changes": changes}
        )
    attach_album_presentation(db, [album])
    return album


@router.delete("/{album_id}")
def delete_album(album_id: int, db: DBSession = Depends(get_db)) -> dict:
    album = _get_album_or_404(db, album_id)
    name = album.name
    moved_up = album_tree_service.delete_album(db, album)
    for child in moved_up:
        _queue_rebuild(db, child)
    record_activity(
        db,
        "album_deleted",
        f'Deleted album "{name}"'
        + (f" and moved its {len(moved_up)} sub-album(s) up a level" if moved_up else ""),
        entity=("album", album_id),
        data={"movedUp": [child.id for child in moved_up]},
    )
    return {"ok": True}


@router.post("/{album_id}/move", response_model=AlbumOut)
def move_album(album_id: int, payload: AlbumMoveRequest, db: DBSession = Depends(get_db)) -> Album:
    album = _get_album_or_404(db, album_id)
    new_parent = _get_album_or_404(db, payload.parent_id) if payload.parent_id else None
    old_label = _path_label(album, db)
    if album.parent_id != payload.parent_id:
        try:
            album_tree_service.move_album(db, album, new_parent)
        except album_tree_service.TreeError as exc:
            raise HTTPException(status_code=400, detail=f"Can't move it there: {exc}") from exc
        _queue_rebuild(db, album)
        record_activity(
            db,
            "album_moved",
            f'Moved "{old_label}" '
            + (f'into "{_path_label(new_parent, db)}"' if new_parent else "to the top level"),
            entity=("album", album.id),
            data={"parentId": payload.parent_id},
        )
    db.refresh(album)
    attach_album_presentation(db, [album])
    return album


@router.post("/{album_id}/combine", response_model=AlbumOut)
def combine_album(
    album_id: int, payload: AlbumCombineRequest, db: DBSession = Depends(get_db)
) -> Album:
    """Merges this album into the target; this album is deleted."""
    source = _get_album_or_404(db, album_id)
    target = _get_album_or_404(db, payload.target_id)
    source_label = _path_label(source, db)
    try:
        album_tree_service.combine_albums(db, source, target)
    except album_tree_service.TreeError as exc:
        raise HTTPException(status_code=400, detail=f"Can't combine them: {exc}") from exc
    target_label = _path_label(target, db)
    new_name = payload.name.strip() if payload.name else None
    renamed = bool(new_name) and new_name != target.name
    if renamed:
        # Before the rebuild is queued, so the worker links into the new folder.
        target.name = new_name
        db.commit()
        album_export_service.rename_export_folder(db, target)
    _queue_rebuild(db, target)
    record_activity(
        db,
        "albums_combined",
        f'Combined "{source_label}" into "{target_label}"'
        + (f' and renamed it "{new_name}"' if renamed else ""),
        entity=("album", target.id),
        data={
            "sourceId": album_id,
            "sourceName": source_label,
            "renamedTo": new_name if renamed else None,
        },
    )
    db.refresh(target)
    attach_album_presentation(db, [target])
    return target


@router.post("/{album_id}/flatten", response_model=AlbumOut)
def flatten_album(album_id: int, db: DBSession = Depends(get_db)) -> Album:
    """Pulls every sub-album's photos into this album and deletes them."""
    album = _get_album_or_404(db, album_id)
    absorbed = len(album_export_service.descendants(db, album))
    album_tree_service.flatten_album(db, album)
    _queue_rebuild(db, album)
    record_activity(
        db,
        "album_flattened",
        f'Flattened "{_path_label(album, db)}": {absorbed} sub-album(s) merged into it',
        entity=("album", album.id),
        data={"absorbed": absorbed},
    )
    db.refresh(album)
    attach_album_presentation(db, [album])
    return album


@router.post("/{album_id}/restore-removed", response_model=AlbumOut)
def restore_removed_photos(album_id: int, db: DBSession = Depends(get_db)) -> Album:
    """Forgets hand removals so the album's folders fill it back in."""
    album = _get_album_or_404(db, album_id)
    count = folder_album_service.forget_removals(db, album_id)
    if count:
        _queue_folder_sync(db, album_id)
        record_activity(
            db,
            "album_removals_restored",
            f'Restored {count} removed photo(s) to "{album.name}"',
            entity=("album", album.id),
            data={"count": count},
        )
    attach_album_presentation(db, [album])
    return album


@router.post("/{album_id}/mode", response_model=AlbumOut)
def set_album_mode(
    album_id: int, payload: AlbumModeRequest, db: DBSession = Depends(get_db)
) -> Album:
    if payload.mode not in VALID_MODES:
        raise HTTPException(status_code=400, detail=f"mode must be one of {VALID_MODES}")
    album = _get_album_or_404(db, album_id)

    if payload.mode != album.mode:
        if payload.mode == "plex_visible":
            # The folder was removed when Plex was turned off, so name it
            # after the album's current name.
            album.mode = "plex_visible"
            album_export_service.ensure_export_slugs(db, album)
            db.commit()
            job_queue.enqueue_job(
                db,
                "album_export",
                target_type="album",
                target_id=album.id,
                params={"album_id": album.id, "op": "enable_plex"},
            )
            record_activity(
                db,
                "album_plex_enabled",
                f'Made "{album.name}" a Plex album',
                entity=("album", album.id),
            )
        else:
            album.mode = "tool_only"
            db.commit()
            job_queue.enqueue_job(
                db,
                "album_export",
                target_type="album",
                target_id=album.id,
                params={"album_id": album.id, "op": "disable_plex"},
            )
            record_activity(
                db,
                "album_plex_disabled",
                f'"{album.name}" is no longer a Plex album',
                entity=("album", album.id),
            )
        db.refresh(album)

    attach_album_presentation(db, [album])
    return album


@router.get("/{album_id}/photos", response_model=PhotoListResponse)
def list_album_photos(
    album_id: int,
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
    _get_album_or_404(db, album_id)
    query = (
        db.query(Photo)
        .join(AlbumPhoto, AlbumPhoto.photo_id == Photo.id)
        .filter(AlbumPhoto.album_id == album_id)
    )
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
    # No explicit sort requested -> preserve the album's manual photo ordering
    # rather than switching to a photo-attribute sort nobody asked for.
    ordered = apply_photo_sort(query, sort) if sort else query.order_by(AlbumPhoto.position)
    items = ordered.offset((page - 1) * page_size).limit(page_size).all()
    attach_derivative_ids(db, items)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/{album_id}/photos/bulk")
def bulk_album_photos(
    album_id: int, payload: BulkAlbumPhotosRequest, db: DBSession = Depends(get_db)
) -> dict:
    album = _get_album_or_404(db, album_id)

    if payload.remove:
        removed_ids = []
        for photo_id in payload.photo_ids:
            album_photo = db.get(AlbumPhoto, (album_id, photo_id))
            if album_photo is not None:
                db.delete(album_photo)
                removed_ids.append(photo_id)
        db.commit()
        folder_album_service.remember_removals(db, album_id, removed_ids)
        if album.mode == "plex_visible" and removed_ids:
            job_queue.enqueue_job(
                db,
                "album_export",
                target_type="album",
                target_id=album.id,
                params={"album_id": album.id, "op": "remove", "photo_ids": removed_ids},
            )
        if removed_ids:
            record_activity(
                db,
                "album_photos_removed",
                f'Removed {len(removed_ids)} photo(s) from "{album.name}"',
                entity=("album", album.id),
                data={"photoIds": removed_ids},
            )
        return {"removed": len(removed_ids)}

    next_position = (
        db.query(func.max(AlbumPhoto.position)).filter(AlbumPhoto.album_id == album_id).scalar()
        or 0
    )
    # Adding a photo back by hand undoes an earlier hand removal.
    folder_album_service.forget_removals(db, album_id, payload.photo_ids)
    added_ids = []
    for photo_id in payload.photo_ids:
        if db.get(AlbumPhoto, (album_id, photo_id)) is not None:
            continue
        photo = db.get(Photo, photo_id)
        if photo is None:
            continue
        next_position += 1
        db.add(AlbumPhoto(album_id=album_id, photo_id=photo_id, position=next_position))
        added_ids.append(photo_id)
    db.commit()
    if album.mode == "plex_visible" and added_ids:
        job_queue.enqueue_job(
            db,
            "album_export",
            target_type="album",
            target_id=album.id,
            params={"album_id": album.id, "op": "add", "photo_ids": added_ids},
        )
    if added_ids:
        record_activity(
            db,
            "album_photos_added",
            f'Added {len(added_ids)} photo(s) to "{album.name}"',
            entity=("album", album.id),
            data={"photoIds": added_ids},
        )
    return {"added": len(added_ids)}
