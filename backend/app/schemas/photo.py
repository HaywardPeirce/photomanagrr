from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.person import PersonInPhotoOut
from app.schemas.tag import TagOut


class PhotoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    library_root_id: int
    relative_path: str
    file_hash: str
    size_bytes: int
    format: str
    width: int | None
    height: int | None
    bit_depth: int | None
    capture_date: datetime | None
    capture_date_source: str
    location_city: str | None
    location_country: str | None
    location_lat: float | None
    location_lng: float | None
    notes: str | None
    is_missing: bool
    processing_status: str
    processing_stage: str | None
    processing_error: str | None
    thumbnail_derivative_id: int | None = None
    current_derivative_id: int | None = None


class PhotoListResponse(BaseModel):
    items: list[PhotoOut]
    total: int
    page: int
    page_size: int


class PhotoDetailOut(PhotoOut):
    tags: list[TagOut] = []
    people: list[PersonInPhotoOut] = []
    exif_json: str | None = None


class RegionIn(BaseModel):
    x: float
    y: float
    w: float
    h: float


class PhotoUpdateRequest(BaseModel):
    location_city: str | None = None
    location_country: str | None = None
    location_lat: float | None = None
    location_lng: float | None = None
    notes: str | None = None
    capture_date: datetime | None = None


class BulkTagRequest(BaseModel):
    photo_ids: list[int]
    add_tags: list[str] = []
    remove_tags: list[str] = []
    add_people: list[int] = []
    remove_people: list[int] = []
    location_city: str | None = None
    location_country: str | None = None
    location_lat: float | None = None
    location_lng: float | None = None
    notes_append: str | None = None
