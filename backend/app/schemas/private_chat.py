from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    title: str | None
    created_at: datetime


class PrivateMessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=8000)


class PrivateMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    conversation_id: UUID
    role: str
    body: str
    citations: list[dict[str, Any]]
    status: str
    created_at: datetime


class ShareCreate(BaseModel):
    message_ids: list[UUID] = Field(min_length=1, max_length=100)
    target_scope_type: Literal["channel", "workspace"] | None = None
    target_scope_id: UUID | None = None


class SharePreviewCreate(BaseModel):
    message_ids: list[UUID] = Field(min_length=1, max_length=100)


class SharePreviewMessage(BaseModel):
    id: UUID
    body: str
    redactions: int


class ShareOut(BaseModel):
    id: UUID
    source_conversation_id: UUID
    target_scope_type: str
    target_scope_id: UUID
    copied_message_ids: list[str]
    created_at: datetime
