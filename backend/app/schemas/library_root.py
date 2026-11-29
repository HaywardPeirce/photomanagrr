from datetime import datetime

from pydantic import BaseModel, ConfigDict


class LibraryRootOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    root_key: str
    label: str
    container_path: str
    enabled: bool
    last_scan_at: datetime | None
    photo_count: int
