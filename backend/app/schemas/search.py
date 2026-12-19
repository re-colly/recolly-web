from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel


class SearchHitOut(BaseModel):
    id: UUID
    content: str
    source_type: str
    source_id: UUID
    scope_type: str
    scope_id: UUID
    repo_ref: dict[str, Any] | None = None
    score: float
