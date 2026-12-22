from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

ProviderName = Literal["gemini", "groq"]
ShareScope = Literal["channel", "workspace"]


class WorkspaceSettings(BaseModel):
    allowed_providers: list[ProviderName] = Field(
        default_factory=lambda: ["gemini", "groq"], min_length=1
    )
    allow_free_tier_keys: bool = True
    default_share_scope: ShareScope = "channel"
    decision_alerts: bool = True


class WorkspaceSettingsUpdate(BaseModel):
    allowed_providers: list[ProviderName] | None = Field(default=None, min_length=1)
    allow_free_tier_keys: bool | None = None
    default_share_scope: ShareScope | None = None
    decision_alerts: bool | None = None


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class WorkspaceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    settings: WorkspaceSettingsUpdate | None = None


class WorkspaceOut(BaseModel):
    id: UUID
    name: str
    owner_id: UUID
    role: str
    settings: WorkspaceSettings = Field(default_factory=WorkspaceSettings)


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
    email: EmailStr | None = None
    display_name: str | None = None
    github_login: str | None = None
    joined_at: datetime | None = None


class AddMemberRequest(BaseModel):
    user_id: UUID
    role: str = Field(default="member", pattern="^(admin|member)$")


class WorkspaceSettingsOut(WorkspaceSettings):
    pass


def parse_workspace_settings(raw: dict[str, Any] | None) -> WorkspaceSettings:
    return WorkspaceSettings.model_validate(raw or {})
