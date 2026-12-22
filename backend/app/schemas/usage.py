from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel


class UsageTotals(BaseModel):
    requests: int
    input_tokens: int
    output_tokens: int


class UsageByMember(BaseModel):
    user_id: UUID | None
    requests: int
    input_tokens: int
    output_tokens: int


class UsageByProvider(BaseModel):
    provider: str
    requests: int
    input_tokens: int
    output_tokens: int


class UsageByRequestType(BaseModel):
    request_type: str
    requests: int
    input_tokens: int
    output_tokens: int


class UsageOut(BaseModel):
    days: int
    totals: UsageTotals
    by_member: list[UsageByMember]
    by_provider: list[UsageByProvider]
    by_request_type: list[UsageByRequestType]
