from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class InstallUrlOut(BaseModel):
    url: str


class RepositoryCreate(BaseModel):
    github_repo_id: int
    installation_id: int
    full_name: str = Field(
        min_length=3, max_length=255, pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"
    )
    default_branch: str = Field(default="main", max_length=120)
    ignore_patterns: list[str] = Field(default_factory=list, max_length=200)


class RepositoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    github_repo_id: int
    installation_id: int
    full_name: str
    default_branch: str
    status: str
    last_indexed_sha: str | None
    created_at: datetime


class GitHubCallbackOut(BaseModel):
    workspace_id: UUID
    installation_id: int


class ReviewRequest(BaseModel):
    channel_id: UUID
