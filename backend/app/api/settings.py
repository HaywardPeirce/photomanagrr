import os

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DBSession

from app.config import get_settings
from app.db.session import get_db
from app.models import AppLog, AppSettings, Job, LibraryRoot
from app.schemas.app_log import AppLogOut
from app.schemas.job import JobOut
from app.schemas.library_root import LibraryRootOut
from app.schemas.plex import (
    PlexSectionOut,
    PlexSettingsOut,
    PlexSettingsUpdate,
    PlexTestResult,
)
from app.services import job_queue, plex_service, settings_service, storage_service

router = APIRouter(prefix="/settings", tags=["settings"])


class ConversionDefaultsOut(BaseModel):
    default_convert_format: str
    default_convert_quality: int


class ConversionDefaultsUpdate(BaseModel):
    default_convert_format: str | None = None
    default_convert_quality: int | None = Field(default=None, ge=1, le=100)


@router.get("/library-roots", response_model=list[LibraryRootOut])
def list_library_roots(db: DBSession = Depends(get_db)) -> list[LibraryRoot]:
    return db.query(LibraryRoot).order_by(LibraryRoot.label).all()


class MediaPathsOut(BaseModel):
    family_media_container_path: str
    derivatives_dir: str
    plex_export_dir: str


@router.get("/media-paths", response_model=MediaPathsOut)
def get_media_paths() -> MediaPathsOut:
    """Where generated output lives -- the counterpart to the read-only
    library roots above. Configured via FAMILY_MEDIA_HOST_PATH/CONTAINER_PATH
    in .env, same env-var/restart-required model as library roots."""
    settings = get_settings()
    return MediaPathsOut(
        family_media_container_path=settings.family_media_container_path,
        derivatives_dir=settings.derivatives_dir,
        plex_export_dir=settings.plex_export_dir,
    )


@router.post("/library-roots/{root_id}/scan", response_model=JobOut)
def scan_library_root(root_id: int, db: DBSession = Depends(get_db)) -> Job:
    root = db.get(LibraryRoot, root_id)
    if root is None:
        raise HTTPException(status_code=404, detail="Library root not found")
    if not root.enabled:
        raise HTTPException(status_code=400, detail="Library root is disabled")
    return job_queue.enqueue_job(
        db, "scan", target_type="library_root", target_id=root.id, dedupe=True
    )


def _plex_settings_out(settings: AppSettings) -> dict:
    return {
        "plex_base_url": settings.plex_base_url,
        "plex_section_id": settings.plex_section_id,
        "plex_auto_refresh": settings.plex_auto_refresh,
        "has_token": bool(settings.plex_token),
    }


@router.get("/plex", response_model=PlexSettingsOut)
def get_plex_settings(db: DBSession = Depends(get_db)) -> dict:
    return _plex_settings_out(settings_service.get_app_settings(db))


@router.patch("/plex", response_model=PlexSettingsOut)
def update_plex_settings(payload: PlexSettingsUpdate, db: DBSession = Depends(get_db)) -> dict:
    settings = settings_service.get_app_settings(db)
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(settings, field, value)
    db.commit()
    db.refresh(settings)
    return _plex_settings_out(settings)


@router.post("/plex/test", response_model=PlexTestResult)
def test_plex_connection(db: DBSession = Depends(get_db)) -> dict:
    settings = settings_service.get_app_settings(db)
    if not settings.plex_base_url or not settings.plex_token:
        return {"ok": False, "error": "Plex server URL and token must be configured first."}
    return plex_service.test_connection(settings.plex_base_url, settings.plex_token)


@router.get("/plex/sections", response_model=list[PlexSectionOut])
def list_plex_sections(db: DBSession = Depends(get_db)) -> list[dict]:
    settings = settings_service.get_app_settings(db)
    if not settings.plex_base_url or not settings.plex_token:
        raise HTTPException(
            status_code=400, detail="Plex server URL and token must be configured first."
        )
    try:
        return plex_service.list_sections(settings.plex_base_url, settings.plex_token)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/plex/refresh")
def trigger_plex_refresh(db: DBSession = Depends(get_db)) -> dict:
    settings = settings_service.get_app_settings(db)
    if not (settings.plex_base_url and settings.plex_token and settings.plex_section_id):
        raise HTTPException(
            status_code=400,
            detail="Plex server URL, token, and library section must be configured first.",
        )
    ok = plex_service.refresh_section(
        settings.plex_base_url, settings.plex_token, settings.plex_section_id
    )
    return {"ok": ok}


@router.get("/conversion-defaults", response_model=ConversionDefaultsOut)
def get_conversion_defaults(db: DBSession = Depends(get_db)) -> AppSettings:
    return settings_service.get_app_settings(db)


@router.patch("/conversion-defaults", response_model=ConversionDefaultsOut)
def update_conversion_defaults(
    payload: ConversionDefaultsUpdate, db: DBSession = Depends(get_db)
) -> AppSettings:
    settings = settings_service.get_app_settings(db)
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(settings, field, value)
    db.commit()
    db.refresh(settings)
    return settings


@router.get("/backup/database")
def download_database_backup() -> FileResponse:
    settings = get_settings()
    if not os.path.isfile(settings.database_path):
        raise HTTPException(status_code=404, detail="Database file not found")
    return FileResponse(
        settings.database_path,
        media_type="application/vnd.sqlite3",
        filename="photomanagrr-backup.sqlite",
    )


@router.get("/storage")
def get_storage_summary(db: DBSession = Depends(get_db)) -> dict:
    return storage_service.get_storage_summary(db)


@router.post("/storage/purge-unused-derivatives", response_model=JobOut)
def purge_unused_derivatives(db: DBSession = Depends(get_db)) -> Job:
    return job_queue.enqueue_job(db, "purge_derivatives", dedupe=True)


@router.post("/storage/regenerate-thumbnails", response_model=JobOut)
def regenerate_thumbnails(db: DBSession = Depends(get_db)) -> Job:
    return job_queue.enqueue_job(db, "thumbnail_regen", dedupe=True)


@router.get("/logs", response_model=list[AppLogOut])
def list_app_logs(
    level: str | None = None,
    limit: int = 200,
    db: DBSession = Depends(get_db),
) -> list[AppLog]:
    query = db.query(AppLog)
    if level:
        query = query.filter(AppLog.level == level.upper())
    return query.order_by(AppLog.created_at.desc()).limit(min(limit, 1000)).all()
