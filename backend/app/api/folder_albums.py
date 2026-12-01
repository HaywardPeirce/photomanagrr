import os

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session as DBSession

from app.db.session import get_db
from app.models import AlbumFolder, FolderAlbumRule, Job, LibraryRoot
from app.schemas.album import (
    FolderAlbumRuleCreate,
    FolderAlbumRuleOut,
    FolderAlbumRuleUpdate,
    FolderListing,
)
from app.schemas.job import JobOut
from app.services import folder_album_service, job_queue
from app.services.activity import record_activity

router = APIRouter(tags=["folder albums"])


def _get_root_or_404(db: DBSession, root_id: int) -> LibraryRoot:
    root = db.get(LibraryRoot, root_id)
    if root is None:
        raise HTTPException(status_code=404, detail="Library root not found")
    return root


def _get_rule_or_404(db: DBSession, rule_id: int) -> FolderAlbumRule:
    rule = db.get(FolderAlbumRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Folder album rule not found")
    return rule


def _rule_label(db: DBSession, rule: FolderAlbumRule) -> str:
    root = db.get(LibraryRoot, rule.library_root_id)
    return os.path.join(root.label if root else "?", rule.folder_path)


def _present(db: DBSession, rules: list[FolderAlbumRule]) -> list[FolderAlbumRule]:
    labels = dict(db.query(LibraryRoot.id, LibraryRoot.label).all())
    rule_ids = [rule.id for rule in rules]
    album_counts = dict(
        db.query(AlbumFolder.rule_id, func.count(func.distinct(AlbumFolder.album_id)))
        .filter(AlbumFolder.rule_id.in_(rule_ids), AlbumFolder.album_id.isnot(None))
        .group_by(AlbumFolder.rule_id)
        .all()
    )
    left_out = dict(
        db.query(AlbumFolder.rule_id, func.count(AlbumFolder.id))
        .filter(AlbumFolder.rule_id.in_(rule_ids), AlbumFolder.album_id.is_(None))
        .group_by(AlbumFolder.rule_id)
        .all()
    )
    for rule in rules:
        rule.library_root_label = labels.get(rule.library_root_id, "")
        rule.album_count = album_counts.get(rule.id, 0)
        rule.left_out_count = left_out.get(rule.id, 0)
    return rules


def _queue_sync(db: DBSession, rule: FolderAlbumRule) -> Job:
    return job_queue.enqueue_job(
        db, "folder_album_sync", target_type="folder_album_rule", target_id=rule.id, dedupe=True
    )


@router.get("/library-roots/{root_id}/folders", response_model=FolderListing)
def list_folders(root_id: int, path: str = "", db: DBSession = Depends(get_db)) -> dict:
    """Subfolders of a folder in a library root, for the folder picker."""
    root = _get_root_or_404(db, root_id)
    try:
        folder_path = folder_album_service.normalize_folder_path(path)
        folders = folder_album_service.list_subfolders(root, folder_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"No folder {path!r} in {root.label}") from exc
    return {"path": folder_path, "folders": folders}


@router.get("/folder-album-rules", response_model=list[FolderAlbumRuleOut])
def list_rules(db: DBSession = Depends(get_db)) -> list[FolderAlbumRule]:
    return _present(db, db.query(FolderAlbumRule).order_by(FolderAlbumRule.id).all())


@router.post("/folder-album-rules", response_model=FolderAlbumRuleOut)
def create_rule(payload: FolderAlbumRuleCreate, db: DBSession = Depends(get_db)) -> FolderAlbumRule:
    root = _get_root_or_404(db, payload.library_root_id)
    try:
        folder_path = folder_album_service.normalize_folder_path(payload.folder_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not os.path.isdir(os.path.join(root.container_path, folder_path)):
        raise HTTPException(status_code=400, detail=f"No folder {folder_path!r} in {root.label}")
    existing = folder_album_service.overlapping_rule(db, root.id, folder_path)
    if existing is not None:
        raise HTTPException(
            status_code=400,
            detail=f"{_rule_label(db, existing)} already makes albums from this folder or one"
            " that overlaps it",
        )
    rule = FolderAlbumRule(
        library_root_id=root.id, folder_path=folder_path, plex_visible=payload.plex_visible
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    record_activity(
        db,
        "folder_rule_created",
        f"Making albums from the folders in {_rule_label(db, rule)}"
        + (" (also Plex albums)" if rule.plex_visible else ""),
        data={"ruleId": rule.id, "plexVisible": rule.plex_visible},
    )
    _queue_sync(db, rule)
    return _present(db, [rule])[0]


@router.patch("/folder-album-rules/{rule_id}", response_model=FolderAlbumRuleOut)
def update_rule(
    rule_id: int, payload: FolderAlbumRuleUpdate, db: DBSession = Depends(get_db)
) -> FolderAlbumRule:
    """The Plex setting only affects albums created from now on; existing
    albums keep their own. A new folder lets go of folders now outside it
    (their albums stay, as ordinary albums) and syncs the new one."""
    rule = _get_rule_or_404(db, rule_id)
    if payload.folder_path is not None:
        root = _get_root_or_404(db, rule.library_root_id)
        try:
            folder_path = folder_album_service.normalize_folder_path(payload.folder_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if folder_path != rule.folder_path:
            if not os.path.isdir(os.path.join(root.container_path, folder_path)):
                raise HTTPException(
                    status_code=400, detail=f"No folder {folder_path!r} in {root.label}"
                )
            existing = folder_album_service.overlapping_rule(
                db, root.id, folder_path, exclude_id=rule.id
            )
            if existing is not None:
                raise HTTPException(
                    status_code=400,
                    detail=f"{_rule_label(db, existing)} already makes albums from this folder"
                    " or one that overlaps it",
                )
            old_label = _rule_label(db, rule)
            let_go = folder_album_service.change_rule_folder(db, rule, folder_path)
            record_activity(
                db,
                "folder_rule_updated",
                f"Changed the folder {old_label} to {_rule_label(db, rule)}"
                + (f"; {let_go} folder(s) outside it became ordinary albums" if let_go else ""),
                data={"ruleId": rule.id, "from": old_label, "letGo": let_go},
            )
            _queue_sync(db, rule)
    if payload.plex_visible is not None and payload.plex_visible != rule.plex_visible:
        rule.plex_visible = payload.plex_visible
        db.commit()
        record_activity(
            db,
            "folder_rule_updated",
            f"New albums from {_rule_label(db, rule)} "
            + ("will also be Plex albums" if rule.plex_visible else "won't be Plex albums"),
            data={"ruleId": rule.id, "plexVisible": rule.plex_visible},
        )
    return _present(db, [rule])[0]


@router.delete("/folder-album-rules/{rule_id}")
def delete_rule(rule_id: int, db: DBSession = Depends(get_db)) -> dict:
    """Stops making albums from the folder. Albums already made stay, with
    their photos, as ordinary albums."""
    rule = _get_rule_or_404(db, rule_id)
    label = _rule_label(db, rule)
    folder_album_service.detach_rule(db, rule)
    db.delete(rule)
    db.commit()
    record_activity(
        db,
        "folder_rule_deleted",
        f"Stopped making albums from {label}; its albums stay as ordinary albums",
        data={"ruleId": rule_id},
    )
    return {"ok": True}


@router.post("/folder-album-rules/{rule_id}/sync", response_model=JobOut)
def sync_rule(rule_id: int, db: DBSession = Depends(get_db)) -> Job:
    return _queue_sync(db, _get_rule_or_404(db, rule_id))


@router.post("/folder-album-rules/{rule_id}/restore-left-out", response_model=JobOut)
def restore_left_out(rule_id: int, db: DBSession = Depends(get_db)) -> Job:
    """Forgets that folders' albums were deleted, so the next sync makes
    albums for them again."""
    rule = _get_rule_or_404(db, rule_id)
    count = (
        db.query(AlbumFolder)
        .filter(AlbumFolder.rule_id == rule.id, AlbumFolder.album_id.is_(None))
        .delete(synchronize_session=False)
    )
    db.commit()
    if count:
        record_activity(
            db,
            "folder_rule_updated",
            f"Making albums again for {count} left-out folder(s) in {_rule_label(db, rule)}",
            data={"ruleId": rule.id, "restored": count},
        )
    return _queue_sync(db, rule)
