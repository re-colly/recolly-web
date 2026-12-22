from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, get_current_user, require_workspace_role
from app.core.config import get_settings
from app.core.db import get_session
from app.models.user import User
from app.schemas.decision import (
    DecisionCreate,
    DecisionOut,
    DecisionPropose,
    DecisionProposeQueuedOut,
)
from app.services.channels import ChannelError
from app.services.decisions import (
    DecisionError,
    confirm_decision,
    create_decision,
    create_pending_decision,
    delete_decision,
    list_channel_decisions,
    list_workspace_decisions,
    propose_decision,
)
from app.services.events import publish_event
from app.services.providers.base import NoProviderKeyError, ProviderError
from app.workers.queue import enqueue_decision_index, enqueue_decision_proposal

router = APIRouter(tags=["decisions"])


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, NoProviderKeyError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    if isinstance(exc, ProviderError):
        return HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc) or "provider request failed",
        )
    return HTTPException(
        status_code=getattr(exc, "status_code", 400),
        detail=getattr(exc, "detail", "error"),
    )


def _event(decision) -> dict:
    return jsonable_encoder(DecisionOut.model_validate(decision))


@router.get("/channels/{channel_id}/decisions", response_model=list[DecisionOut])
async def channel_index(
    channel_id: UUID,
    decision_status: str | None = Query(
        default=None, alias="status", pattern="^(pending|proposed|confirmed)$"
    ),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[DecisionOut]:
    try:
        rows = await list_channel_decisions(
            session,
            channel_id=channel_id,
            user_id=user.id,
            status_filter=decision_status,
        )
    except (ChannelError, DecisionError) as exc:
        raise _error(exc) from None
    return [DecisionOut.model_validate(row) for row in rows]


@router.get("/workspaces/{workspace_id}/decisions", response_model=list[DecisionOut])
async def workspace_index(
    decision_status: str | None = Query(
        default=None, alias="status", pattern="^(pending|proposed|confirmed)$"
    ),
    ctx: WorkspaceContext = Depends(require_workspace_role()),
    session: AsyncSession = Depends(get_session),
) -> list[DecisionOut]:
    rows = await list_workspace_decisions(
        session,
        workspace_id=ctx.workspace_id,
        user_id=ctx.user.id,
        status_filter=decision_status,
    )
    return [DecisionOut.model_validate(row) for row in rows]


@router.post(
    "/channels/{channel_id}/decisions",
    response_model=DecisionOut,
    status_code=status.HTTP_201_CREATED,
)
async def create(
    channel_id: UUID,
    payload: DecisionCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> DecisionOut:
    try:
        decision = await create_decision(
            session,
            channel_id=channel_id,
            user_id=user.id,
            title=payload.title,
            summary=payload.summary,
            source_message_ids=payload.source_message_ids,
        )
    except (ChannelError, DecisionError) as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    await publish_event(
        decision.workspace_id,
        "channel",
        channel_id,
        {"type": "decision.proposed", "decision": _event(decision)},
    )
    return DecisionOut.model_validate(decision)


@router.post(
    "/channels/{channel_id}/decisions/propose",
    response_model=DecisionOut | DecisionProposeQueuedOut,
)
async def propose(
    channel_id: UUID,
    payload: DecisionPropose,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    if get_settings().run_jobs_inline:
        try:
            decision = await propose_decision(
                session,
                channel_id=channel_id,
                user_id=user.id,
                message_ids=payload.message_ids,
            )
        except (ChannelError, DecisionError, NoProviderKeyError, ProviderError) as exc:
            await session.rollback()
            raise _error(exc) from None
        await session.commit()
        await publish_event(
            decision.workspace_id,
            "channel",
            channel_id,
            {"type": "decision.proposed", "decision": _event(decision)},
        )
        return JSONResponse(
            status_code=status.HTTP_201_CREATED,
            content=jsonable_encoder(DecisionOut.model_validate(decision)),
        )

    try:
        decision = await create_pending_decision(
            session,
            channel_id=channel_id,
            user_id=user.id,
            source_message_ids=payload.message_ids,
        )
    except (ChannelError, DecisionError) as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    await enqueue_decision_proposal(
        workspace_id=decision.workspace_id,
        channel_id=channel_id,
        decision_id=decision.id,
        asker_id=user.id,
    )
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={"id": str(decision.id), "status": decision.status},
    )


@router.post(
    "/channels/{channel_id}/decisions/{decision_id}/confirm",
    response_model=DecisionOut,
)
async def confirm(
    channel_id: UUID,
    decision_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> DecisionOut:
    try:
        decision = await confirm_decision(
            session,
            channel_id=channel_id,
            decision_id=decision_id,
            user_id=user.id,
        )
    except (ChannelError, DecisionError) as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    await publish_event(
        decision.workspace_id,
        "channel",
        channel_id,
        {"type": "decision.confirmed", "decision": _event(decision)},
    )
    await enqueue_decision_index(
        workspace_id=decision.workspace_id,
        channel_id=channel_id,
        decision_id=decision.id,
        actor_id=user.id,
    )
    return DecisionOut.model_validate(decision)


@router.delete(
    "/channels/{channel_id}/decisions/{decision_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def destroy(
    channel_id: UUID,
    decision_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    try:
        workspace_id = await delete_decision(
            session, channel_id=channel_id, decision_id=decision_id, user_id=user.id
        )
    except (ChannelError, DecisionError) as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    await publish_event(
        workspace_id,
        "channel",
        channel_id,
        {"type": "decision.deleted", "decision_id": str(decision_id)},
    )
