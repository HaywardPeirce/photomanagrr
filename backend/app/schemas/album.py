from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AlbumOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    mode: str
    export_slug: str | None
    cover_photo_id: int | None
    created_at: datetime
    updated_at: datetime
    photo_count: int = 0
    cover_thumbnail_derivative_id: int | None = None


class AlbumCreateRequest(BaseModel):
    name: str
    mode: str = "tool_only"


class AlbumUpdateRequest(BaseModel):
    name: str | None = None
    cover_photo_id: int | None = None


class AlbumModeRequest(BaseModel):
    mode: str


class BulkAlbumPhotosRequest(BaseModel):
    photo_ids: list[int]
    remove: bool = False
