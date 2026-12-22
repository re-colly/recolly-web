from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel


class OnboardingModuleOut(BaseModel):
    module: str
    document_count: int
    sample_paths: list[str]
    highlights: list[str]


class OnboardingSummaryOut(BaseModel):
    scope_type: str
    scope_id: UUID
    summary: str
    source_count: int
    modules: list[OnboardingModuleOut] = []
