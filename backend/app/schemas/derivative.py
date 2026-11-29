from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DerivativeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    photo_id: int
    kind: str
    parent_derivative_id: int | None
    format: str
    width: int | None
    height: int | None
    quality: int | None
    ops_json: str | None
    is_current_viewable: bool
    created_at: datetime
