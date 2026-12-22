from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class CatchUpOut(BaseModel):
    body: str  # markdown that cites its sources like [S1]
    citations: list[dict[str, Any]]
    source_count: int
    since: datetime | None = None
    written_by_ai: bool  # false: no AI key, so this is a plain list of facts
