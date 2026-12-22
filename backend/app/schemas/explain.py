from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


class ExplanationSource(BaseModel):
    """The same shape as a citation, plus whether the answer used it."""

    id: str
    used: bool
    source_type: str
    source_id: str
    label: str
    snippet: str
    scope_type: str
    scope_id: str
    repo_ref: dict[str, Any] | None = None


class ExplanationOut(BaseModel):
    recorded: bool  # false for answers from before this was saved
    audience: Literal["public_channel", "restricted_channel", "private_chat"]
    recent_messages: int = 0
    sources: list[ExplanationSource] = []
    hidden_sources: int = 0  # sources this viewer can no longer open
    provider: str | None = None
    model: str | None = None
