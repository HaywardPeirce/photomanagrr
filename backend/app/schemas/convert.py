from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field

# The only formats image_service can encode a view-optimized derivative as.
# Case-insensitive on input ("jpeg" works), always stored upper-case.
ConvertFormat = Annotated[
    Literal["JPEG", "AVIF"],
    BeforeValidator(lambda v: v.upper() if isinstance(v, str) else v),
]


class ConvertRequest(BaseModel):
    format: ConvertFormat | None = None
    quality: int | None = Field(default=None, ge=1, le=100)


class BulkConvertRequest(BaseModel):
    photo_ids: list[int]
    format: ConvertFormat | None = None
    quality: int | None = Field(default=None, ge=1, le=100)
