import os

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session as DBSession

from app.config import get_settings
from app.db.session import get_db
from app.models import Derivative

router = APIRouter(prefix="/derivatives", tags=["derivatives"])

_MEDIA_TYPES = {"JPEG": "image/jpeg", "AVIF": "image/avif", "PNG": "image/png"}


@router.get("/{derivative_id}/file")
def get_derivative_file(derivative_id: int, db: DBSession = Depends(get_db)) -> FileResponse:
    derivative = db.get(Derivative, derivative_id)
    if derivative is None:
        raise HTTPException(status_code=404, detail="Derivative not found")

    settings = get_settings()
    absolute_path = os.path.join(settings.derivatives_dir, derivative.storage_path)
    if not os.path.isfile(absolute_path):
        raise HTTPException(status_code=404, detail="Derivative file missing on disk")

    media_type = _MEDIA_TYPES.get(derivative.format.upper(), "application/octet-stream")
    return FileResponse(absolute_path, media_type=media_type)
