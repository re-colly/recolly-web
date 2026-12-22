from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_session
from app.models.user import User
from app.schemas.explain import ExplanationOut
from app.schemas.message import FeedbackUpdate, MessageCreate, MessageOut, MessageUpdate
from app.services.channels import ChannelError, assert_channel_access
from app.services.decision_alerts import alert_map, dismiss_alert, publish_alert
from app.services.events import publish_event
from app.services.explain import explain_message
from app.services.messages import (
    MessageError,
    delete_message,
    edit_message,
    feedback_map,
    list_messages,
    post_message,
    rate_message,
    start_retry,
)
from app.services.reactions import reaction_map
from app.workers.queue import enqueue_agent_job, enqueue_message_index

router = APIRouter(tags=["messages"])


def _error(exc: Exception) -> HTTPException:
    status_code = getattr(exc, "status_code", 400)
    detail = getattr(exc, "detail", "error")
    return HTTPException(status_code=status_code, detail=detail)


def _event(message) -> dict:
    return {
        "id": str(message.id),
        "workspace_id": str(message.workspace_id),
        "channel_id": str(message.channel_id),
        "thread_root_id": str(message.thread_root_id) if message.thread_root_id else None,
        "author_id": str(message.author_id),
        "author_type": message.author_type,
        "client_id": message.client_id,
        "body": message.body,
        "citations": message.citations,
        "status": message.status,
        "key_used": message.key_used,
        "edited_at": message.edited_at,
        "deleted_at": message.deleted_at,
        "created_at": message.created_at,
    }


@router.post(
    "/channels/{channel_id}/messages",
    response_model=MessageOut,
    status_code=status.HTTP_201_CREATED,
)
async def create(
    channel_id: UUID,
    payload: MessageCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MessageOut:
    try:
        channel = await assert_channel_access(session, channel_id, user.id)
        message, created = await post_message(
            session,
            channel=channel,
            author=user,
            client_id=payload.client_id,
            body=payload.body,
            thread_root_id=payload.thread_root_id,
        )
    except (ChannelError, MessageError) as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    if created:
        await publish_event(
            channel.workspace_id,
            "channel",
            channel.id,
            {"type": "message.created", "message": _event(message)},
        )
        await enqueue_message_index(
            workspace_id=channel.workspace_id,
            channel_id=channel.id,
            message_id=message.id,
            author_id=user.id,
        )
        if "@agent" in message.body.lower():
            await enqueue_agent_job(
                workspace_id=channel.workspace_id,
                scope_type="channel",
                scope_id=channel.id,
                message_id=message.id,
                asker_id=user.id,
            )
    return MessageOut.model_validate(message)


@router.get("/channels/{channel_id}/messages", response_model=list[MessageOut])
async def index(
    channel_id: UUID,
    after: UUID | None = Query(default=None),
    before: UUID | None = Query(default=None),
    latest: bool = Query(default=False),
    thread_root_id: UUID | None = Query(default=None),
    include_root: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=50),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[MessageOut]:
    try:
        channel = await assert_channel_access(session, channel_id, user.id)
        messages = await list_messages(
            session,
            channel=channel,
            after=after,
            limit=limit,
            thread_root_id=thread_root_id,
            before=before,
            latest=latest,
            include_root=include_root,
        )
    except (ChannelError, MessageError) as exc:
        raise _error(exc) from None
    reactions = await reaction_map(
        session,
        workspace_id=channel.workspace_id,
        message_ids=[message.id for message in messages],
    )
    ratings = await feedback_map(
        session, message_ids=[message.id for message in messages], user_id=user.id
    )
    alerts = await alert_map(
        session,
        workspace_id=channel.workspace_id,
        message_ids=[message.id for message in messages],
        user_id=user.id,
    )
    return [
        MessageOut.model_validate(message).model_copy(
            update={
                "reactions": reactions.get(message.id, []),
                "my_feedback": ratings.get(message.id),
                "alert": alerts.get(message.id),
            }
        )
        for message in messages
    ]


@router.patch("/messages/{message_id}", response_model=MessageOut)
async def update(
    message_id: UUID,
    payload: MessageUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MessageOut:
    try:
        message = await edit_message(
            session, message_id=message_id, user_id=user.id, body=payload.body
        )
    except MessageError as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    reactions = (
        await reaction_map(
            session,
            workspace_id=message.workspace_id,
            message_ids=[message.id],
        )
    ).get(message.id, [])
    await publish_event(
        message.workspace_id,
        "channel",
        message.channel_id,
        {
            "type": "message.updated",
            "message": {**_event(message), "reactions": [item.model_dump() for item in reactions]},
        },
    )
    await enqueue_message_index(
        workspace_id=message.workspace_id,
        channel_id=message.channel_id,
        message_id=message.id,
        author_id=user.id,
    )
    return MessageOut.model_validate(message).model_copy(update={"reactions": reactions})


@router.delete("/messages/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
async def destroy(
    message_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    try:
        message = await delete_message(session, message_id=message_id, user_id=user.id)
    except MessageError as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    await publish_event(
        message.workspace_id,
        "channel",
        message.channel_id,
        {"type": "message.deleted", "message": _event(message)},
    )


@router.post("/messages/{message_id}/retry", response_model=MessageOut)
async def retry(
    message_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MessageOut:
    try:
        message = await start_retry(session, message_id=message_id, user_id=user.id)
    except (ChannelError, MessageError) as exc:
        await session.rollback()
        raise _error(exc) from None
    reactions = (
        await reaction_map(session, workspace_id=message.workspace_id, message_ids=[message.id])
    ).get(message.id, [])
    await session.commit()
    await publish_event(
        message.workspace_id,
        "channel",
        message.channel_id,
        {
            "type": "message.updated",
            "message": {
                **_event(message),
                "reactions": [item.model_dump(mode="json") for item in reactions],
            },
        },
    )
    await enqueue_agent_job(
        workspace_id=message.workspace_id,
        scope_type="channel",
        scope_id=message.channel_id,
        message_id=message.trigger_message_id,
        asker_id=user.id,
        reply_id=message.id,
    )
    return MessageOut.model_validate(message).model_copy(update={"reactions": reactions})


@router.put("/messages/{message_id}/feedback", response_model=MessageOut)
async def feedback(
    message_id: UUID,
    payload: FeedbackUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MessageOut:
    """Save my rating. It is private: other people are not told."""
    try:
        message = await rate_message(
            session, message_id=message_id, user_id=user.id, rating=payload.rating
        )
    except (ChannelError, MessageError) as exc:
        await session.rollback()
        raise _error(exc) from None
    reactions = (
        await reaction_map(session, workspace_id=message.workspace_id, message_ids=[message.id])
    ).get(message.id, [])
    await session.commit()
    return MessageOut.model_validate(message).model_copy(
        update={"reactions": reactions, "my_feedback": payload.rating}
    )


@router.delete("/messages/{message_id}/alert", status_code=status.HTTP_204_NO_CONTENT)
async def remove_alert(
    message_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Dismiss a "you already decided this" note, for everyone."""
    try:
        message = await dismiss_alert(session, message_id=message_id, user_id=user.id)
    except (ChannelError, MessageError) as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    await publish_alert(message, None)


@router.get("/messages/{message_id}/explanation", response_model=ExplanationOut)
async def explanation(
    message_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ExplanationOut:
    """What the agent looked at for this answer."""
    try:
        return await explain_message(session, message_id=message_id, user_id=user.id)
    except (ChannelError, MessageError) as exc:
        raise _error(exc) from None
