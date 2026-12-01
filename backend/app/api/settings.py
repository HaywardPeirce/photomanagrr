import os

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DBSession

from app.config import get_settings
from app.db.session import get_db
from app.models import AppSettings, Derivative, Job, LibraryRoot
from app.schemas.convert import ConvertFormat
from app.schemas.job import JobOut
from app.schemas.library_root import LibraryRootOut
from app.schemas.plex import (
    PlexSectionOut,
    PlexSettingsOut,
    PlexSettingsUpdate,
    PlexTestResult,
)
from app.services import (
    job_queue,
    library_root_service,
    metadata_service,
    plex_service,
    settings_service,
    storage_service,
)
from app.services.activity import record_activity

router = APIRouter(prefix="/settings", tags=["settings"])


class ConversionDefaultsOut(BaseModel):
    default_convert_format: str
    default_convert_quality: int


class ConversionDefaultsUpdate(BaseModel):
    default_convert_format: ConvertFormat | None = None
    default_convert_quality: int | None = Field(default=None, ge=1, le=100)


def _with_configured_label(roots: list[LibraryRoot]) -> list[LibraryRoot]:
    for root in roots:
        root.configured_label = library_root_service.configured_label(root)
    return roots


@router.get("/library-roots", response_model=list[LibraryRootOut])
def list_library_roots(db: DBSession = Depends(get_db)) -> list[LibraryRoot]:
    return _with_configured_label(db.query(LibraryRoot).order_by(LibraryRoot.label).all())


class LibraryRootUpdate(BaseModel):
    # Null (or the .env name) goes back to the name from .env.
    label: str | None = Field(default=None, max_length=200)


@router.patch("/library-roots/{root_id}", response_model=LibraryRootOut)
def update_library_root(
    root_id: int, payload: LibraryRootUpdate, db: DBSession = Depends(get_db)
) -> LibraryRoot:
    root = db.get(LibraryRoot, root_id)
    if root is None:
        raise HTTPException(status_code=404, detail="Library root not found")
    if payload.label is not None and not payload.label.strip():
        raise HTTPException(status_code=400, detail="Enter a name")
    old = root.label
    library_root_service.rename(db, root, payload.label)
    if root.label != old:
        record_activity(
            db,
            "settings_changed",
            f'Renamed library root "{old}" to "{root.label}"',
            data={"libraryRootId": root.id, "from": old, "to": root.label},
        )
    return _with_configured_label([root])[0]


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
    _apply_settings(db, settings, payload.model_dump(exclude_unset=True), "Plex")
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
            detail="Set the Plex server URL, token and library first.",
        )
    ok = plex_service.refresh_section(
        settings.plex_base_url, settings.plex_token, settings.plex_section_id
    )
    plex_service.record_plex_refresh(db, ok, settings.plex_section_id, trigger="manual")
    return {"ok": ok}


@router.get("/conversion-defaults", response_model=ConversionDefaultsOut)
def get_conversion_defaults(db: DBSession = Depends(get_db)) -> AppSettings:
    return settings_service.get_app_settings(db)


@router.patch("/conversion-defaults", response_model=ConversionDefaultsOut)
def update_conversion_defaults(
    payload: ConversionDefaultsUpdate, db: DBSession = Depends(get_db)
) -> AppSettings:
    settings = settings_service.get_app_settings(db)
    _apply_settings(db, settings, payload.model_dump(exclude_unset=True), "Conversion defaults")
    return settings


class BackgroundSettingsOut(BaseModel):
    activity_retention_days: int
    nightly_rescan_enabled: bool


class BackgroundSettingsUpdate(BaseModel):
    activity_retention_days: int | None = Field(default=None, ge=1, le=3650)
    nightly_rescan_enabled: bool | None = None


@router.get("/background", response_model=BackgroundSettingsOut)
def get_background_settings(db: DBSession = Depends(get_db)) -> AppSettings:
    return settings_service.get_app_settings(db)


@router.patch("/background", response_model=BackgroundSettingsOut)
def update_background_settings(
    payload: BackgroundSettingsUpdate, db: DBSession = Depends(get_db)
) -> AppSettings:
    settings = settings_service.get_app_settings(db)
    _apply_settings(db, settings, payload.model_dump(exclude_unset=True), "Background task")
    return settings


# Never written to the activity log, even masked.
_SECRET_FIELDS = {"plex_token"}


def _apply_settings(db: DBSession, settings: AppSettings, data: dict, section: str) -> None:
    changes = {
        field: {"from": getattr(settings, field), "to": value}
        for field, value in data.items()
        if getattr(settings, field) != value
    }
    for field, value in data.items():
        setattr(settings, field, value)
    db.commit()
    db.refresh(settings)
    if not changes:
        return
    labels = ", ".join(field.replace("_", " ") for field in changes)
    record_activity(
        db,
        "settings_changed",
        f"{section} settings changed: {labels}",
        data={
            "section": section,
            "changes": {
                field: ({"changed": True} if field in _SECRET_FIELDS else change)
                for field, change in changes.items()
            },
        },
    )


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


@router.post("/storage/write-metadata", response_model=JobOut)
def write_metadata_to_copies(db: DBSession = Depends(get_db)) -> Job:
    """Writes current details into every existing converted copy -- for
    copies made before metadata was embedded, or to repair them."""
    photo_ids = sorted(
        {
            photo_id
            for (photo_id,) in db.query(Derivative.photo_id).filter(
                Derivative.kind.in_(metadata_service.VIEWABLE_KINDS)
            )
        }
    )
    return job_queue.enqueue_job(
        db, "metadata_sync", target_type="library", dedupe=True, params={"photo_ids": photo_ids}
    )


@router.post("/storage/regenerate-thumbnails", response_model=JobOut)
def regenerate_thumbnails(db: DBSession = Depends(get_db)) -> Job:
    return job_queue.enqueue_job(db, "thumbnail_regen", dedupe=True)
