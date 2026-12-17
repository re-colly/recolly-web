from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class MessageCreate(BaseModel):
    client_id: str | None = Field(default=None, max_length=100)
    body: str = Field(min_length=1, max_length=8000)


class MessageUpdate(BaseModel):
    body: str = Field(min_length=1, max_length=8000)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    channel_id: UUID
    author_id: UUID
    author_type: str
    client_id: str | None
    body: str
    citations: list[dict[str, Any]]
    status: str
    edited_at: datetime | None
    deleted_at: datetime | None
    created_at: datetime
