from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AppLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    level: str
    logger: str | None
    message: str
    created_at: datetime
