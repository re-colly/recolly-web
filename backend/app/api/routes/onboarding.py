from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_session
from app.models.user import User
from app.schemas.catch_up import CatchUpOut
from app.schemas.onboarding import OnboardingSummaryOut
from app.services.catch_up import catch_up_on_channel, catch_up_on_repository
from app.services.channels import ChannelError
from app.services.onboarding import (
    OnboardingError,
    channel_onboarding_summary,
    repository_onboarding_summary,
)
from app.services.providers.base import ProviderError

router = APIRouter(tags=["onboarding"])


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, ProviderError):
        code = 429 if exc.kind == "rate_limited" else 502
        return HTTPException(status_code=code, detail=str(exc))
    return HTTPException(
        status_code=getattr(exc, "status_code", 400),
        detail=getattr(exc, "detail", "error"),
    )


@router.get(
    "/channels/{channel_id}/onboarding-summary",
    response_model=OnboardingSummaryOut,
)
@router.post(
    "/channels/{channel_id}/onboarding-summary",
    response_model=OnboardingSummaryOut,
)
async def channel_summary(
    channel_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> OnboardingSummaryOut:
    try:
        return await channel_onboarding_summary(session, channel_id=channel_id, user_id=user.id)
    except (ChannelError, OnboardingError) as exc:
        raise _error(exc) from None


@router.get(
    "/repositories/{repository_id}/onboarding-summary",
    response_model=OnboardingSummaryOut,
)
@router.post(
    "/repositories/{repository_id}/onboarding-summary",
    response_model=OnboardingSummaryOut,
)
async def repository_summary(
    repository_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> OnboardingSummaryOut:
    try:
        return await repository_onboarding_summary(
            session, repository_id=repository_id, user_id=user.id
        )
    except (ChannelError, OnboardingError) as exc:
        raise _error(exc) from None


@router.post("/channels/{channel_id}/catch-up", response_model=CatchUpOut)
async def channel_catch_up(
    channel_id: UUID,
    days: int | None = Query(default=None, ge=1, le=90),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CatchUpOut:
    try:
        result = await catch_up_on_channel(
            session, channel_id=channel_id, user_id=user.id, days=days
        )
    except (ChannelError, OnboardingError, ProviderError) as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    return result


@router.post("/repositories/{repository_id}/catch-up", response_model=CatchUpOut)
async def repository_catch_up(
    repository_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CatchUpOut:
    try:
        result = await catch_up_on_repository(
            session, repository_id=repository_id, user_id=user.id
        )
    except (ChannelError, OnboardingError, ProviderError) as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    return result
