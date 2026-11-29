from pydantic import BaseModel, Field


class ConvertRequest(BaseModel):
    format: str | None = None
    quality: int | None = Field(default=None, ge=1, le=100)


class BulkConvertRequest(BaseModel):
    photo_ids: list[int]
    format: str | None = None
    quality: int | None = Field(default=None, ge=1, le=100)
