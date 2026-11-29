from typing import Any

from pydantic import BaseModel


class EditRequest(BaseModel):
    base_derivative_id: int | None = None
    ops: list[dict[str, Any]]
