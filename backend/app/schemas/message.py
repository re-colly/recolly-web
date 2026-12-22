from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.decision import DecisionAlertOut


class ReactionCreate(BaseModel):
    emoji: str = Field(min_length=1, max_length=32)


class ReactionOut(BaseModel):
    emoji: str
    count: int
    user_ids: list[UUID]


class ReactionRemove(BaseModel):
    emoji: str = Field(min_length=1, max_length=32)


class MessageReadCreate(BaseModel):
    message_id: UUID


class ChannelUnreadOut(BaseModel):
    channel_id: UUID
    unread_count: int
    last_read_message_id: UUID | None = None


class MessageCreate(BaseModel):
    client_id: str | None = Field(default=None, max_length=100)
    body: str = Field(min_length=1, max_length=8000)
    thread_root_id: UUID | None = None


class MessageUpdate(BaseModel):
    body: str = Field(min_length=1, max_length=8000)


class FeedbackUpdate(BaseModel):
    rating: Literal["up", "down"] | None


class KeyUsed(BaseModel):
    owner: Literal["user", "workspace"]
    provider: str


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    channel_id: UUID
    thread_root_id: UUID | None
    author_id: UUID
    author_type: str
    client_id: str | None
    body: str
    citations: list[dict[str, Any]]
    reactions: list[ReactionOut] = Field(default_factory=list)
    status: str
    key_used: KeyUsed | None = None
    my_feedback: str | None = None
    alert: DecisionAlertOut | None = None
    edited_at: datetime | None
    deleted_at: datetime | None
    created_at: datetime
