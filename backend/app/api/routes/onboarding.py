from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_session
from app.models.user import User
from app.schemas.onboarding import OnboardingSummaryOut
from app.services.channels import ChannelError
from app.services.onboarding import (
    OnboardingError,
    channel_onboarding_summary,
    repository_onboarding_summary,
)

router = APIRouter(tags=["onboarding"])


def _error(exc: Exception) -> HTTPException:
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
