from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class WorkspaceOut(BaseModel):
    id: UUID
    name: str
    owner_id: UUID
    role: str


class InviteCreate(BaseModel):
    email: EmailStr | None = None
    role: str = Field(default="member", pattern="^(admin|member)$")


class InviteOut(BaseModel):
    id: UUID
    token: str
    link: str
    role: str
    expires_at: datetime


class MemberUpdate(BaseModel):
    role: str = Field(min_length=1, max_length=20)


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: UUID
    role: str
