from datetime import datetime

from pydantic import BaseModel, ConfigDict


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    status: str
    trigger: str
    target_type: str | None
    target_id: int | None
    progress_current: int
    progress_total: int
    log_text: str
    error_text: str | None
    summary: str | None
    current_item: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
