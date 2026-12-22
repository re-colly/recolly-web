from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ChannelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern="^[a-z0-9][a-z0-9-]*$")
    visibility: str = Field(default="public", pattern="^(public|restricted)$")


class ChannelUpdate(BaseModel):
    name: str | None = Field(
        default=None, min_length=1, max_length=80, pattern="^[a-z0-9][a-z0-9-]*$"
    )
    visibility: str | None = Field(default=None, pattern="^(public|restricted)$")
    archived: bool | None = None


class ChannelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    name: str
    visibility: str
    archived_at: datetime | None
    created_at: datetime
    is_member: bool = False
    member_count: int = 0


class ChannelMemberAdd(BaseModel):
    user_id: UUID


class ChannelMemberOut(BaseModel):
    user_id: UUID
