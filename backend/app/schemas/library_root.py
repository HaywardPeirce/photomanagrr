from datetime import datetime

from pydantic import BaseModel, ConfigDict


class LibraryRootOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    root_key: str
    label: str
    # The LIBRARY_ROOT_<KEY>_LABEL name, which `label` goes back to when the
    # custom name is cleared.
    configured_label: str
    custom_label: str | None
    container_path: str
    enabled: bool
    last_scan_at: datetime | None
    photo_count: int
