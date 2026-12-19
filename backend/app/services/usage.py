from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import set_request_context
from app.core.security import utcnow
from app.models.usage import UsageRecord
from app.schemas.usage import (
    UsageByMember,
    UsageByProvider,
    UsageByRequestType,
    UsageOut,
    UsageTotals,
)


def _totals(row: object) -> tuple[int, int, int]:
    requests = int(getattr(row, "requests", 0) or 0)
    input_tokens = int(getattr(row, "input_tokens", 0) or 0)
    output_tokens = int(getattr(row, "output_tokens", 0) or 0)
    return requests, input_tokens, output_tokens


async def workspace_usage(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    user_id: UUID,
    elevated: bool,
    days: int = 30,
) -> UsageOut:
    await set_request_context(session, user_id=user_id, workspace_id=workspace_id)
    since = utcnow() - timedelta(days=days)
    base = [
        UsageRecord.workspace_id == workspace_id,
        UsageRecord.created_at >= since,
    ]
    if not elevated:
        base.append(UsageRecord.user_id == user_id)

    request_count = func.count(UsageRecord.id).label("requests")
    input_sum = func.coalesce(func.sum(UsageRecord.input_tokens), 0).label("input_tokens")
    output_sum = func.coalesce(func.sum(UsageRecord.output_tokens), 0).label("output_tokens")

    totals_row = (
        await session.execute(select(request_count, input_sum, output_sum).where(*base))
    ).one()
    requests, input_tokens, output_tokens = _totals(totals_row)

    member_rows = (
        await session.execute(
            select(UsageRecord.user_id, request_count, input_sum, output_sum)
            .where(*base)
            .group_by(UsageRecord.user_id)
            .order_by(func.sum(UsageRecord.input_tokens + UsageRecord.output_tokens).desc())
        )
    ).all()
    provider_rows = (
        await session.execute(
            select(UsageRecord.provider, request_count, input_sum, output_sum)
            .where(*base)
            .group_by(UsageRecord.provider)
            .order_by(func.count(UsageRecord.id).desc())
        )
    ).all()
    request_type_rows = (
        await session.execute(
            select(UsageRecord.request_type, request_count, input_sum, output_sum)
            .where(*base)
            .group_by(UsageRecord.request_type)
            .order_by(func.count(UsageRecord.id).desc())
        )
    ).all()

    return UsageOut(
        days=days,
        totals=UsageTotals(
            requests=requests,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        ),
        by_member=[
            UsageByMember(
                user_id=row.user_id,
                requests=int(row.requests),
                input_tokens=int(row.input_tokens),
                output_tokens=int(row.output_tokens),
            )
            for row in member_rows
        ],
        by_provider=[
            UsageByProvider(
                provider=row.provider,
                requests=int(row.requests),
                input_tokens=int(row.input_tokens),
                output_tokens=int(row.output_tokens),
            )
            for row in provider_rows
        ],
        by_request_type=[
            UsageByRequestType(
                request_type=row.request_type,
                requests=int(row.requests),
                input_tokens=int(row.input_tokens),
                output_tokens=int(row.output_tokens),
            )
            for row in request_type_rows
        ],
    )
