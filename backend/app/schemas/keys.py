from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class KeyCreate(BaseModel):
    provider: str = Field(pattern="^(gemini|groq)$")
    key: str = Field(min_length=10, max_length=500)
    tier: str = Field(default="free", pattern="^(free|paid)$")


class SharedKeyOut(BaseModel):
    provider: str
    tier: str


class KeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider: str
    tier: str
    masked: str
    created_at: datetime
