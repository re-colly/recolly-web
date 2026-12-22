from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DecisionCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=8000)
    source_message_ids: list[UUID] = Field(default_factory=list, max_length=100)


class DecisionPropose(BaseModel):
    message_ids: list[UUID] = Field(min_length=1, max_length=100)


class DecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    channel_id: UUID
    title: str
    summary: str
    status: str
    proposed_by: UUID | None
    confirmed_by: UUID | None
    source_message_ids: list[str]
    created_at: datetime
    confirmed_at: datetime | None


class DecisionAlertOut(BaseModel):
    message_id: UUID
    decision_id: UUID
    title: str
    channel_id: UUID
    source_message_id: UUID | None
    decided_at: datetime
    reason: str


class DecisionProposeQueuedOut(BaseModel):
    id: UUID
    status: str
