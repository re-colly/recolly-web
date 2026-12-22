from __future__ import annotations

from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, get_current_user, require_workspace_role
from app.core.db import get_session
from app.models.user import User
from app.schemas.message import ChannelUnreadOut, MessageReadCreate, ReactionCreate, ReactionOut
from app.services.channels import ChannelError
from app.services.events import publish_event
from app.services.messages import MessageError
from app.services.reactions import add_reaction, reactions_for_message, remove_reaction
from app.services.reads import mark_channel_read, unread_for_channel, unread_for_workspace

router = APIRouter(tags=["reactions"])


def _error(exc: Exception) -> HTTPException:
    return HTTPException(
        status_code=getattr(exc, "status_code", 400),
        detail=getattr(exc, "detail", "error"),
    )


@router.get(
    "/channels/{channel_id}/messages/{message_id}/reactions",
    response_model=list[ReactionOut],
)
async def index(
    channel_id: UUID,
    message_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[ReactionOut]:
    try:
        return await reactions_for_message(
            session,
            channel_id=channel_id,
            message_id=message_id,
            user_id=user.id,
        )
    except (ChannelError, MessageError) as exc:
        raise _error(exc) from None


@router.post(
    "/channels/{channel_id}/messages/{message_id}/reactions",
    response_model=ReactionOut,
    status_code=status.HTTP_201_CREATED,
)
async def create(
    channel_id: UUID,
    message_id: UUID,
    payload: ReactionCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ReactionOut:
    try:
        added = await add_reaction(
            session,
            channel_id=channel_id,
            message_id=message_id,
            user_id=user.id,
            emoji=payload.emoji,
        )
        reactions = await reactions_for_message(
            session,
            channel_id=channel_id,
            message_id=message_id,
            user_id=user.id,
        )
    except (ChannelError, MessageError) as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    await publish_event(
        added.workspace_id,
        "channel",
        channel_id,
        {
            "type": "message.reaction",
            "message_id": str(message_id),
            "reactions": [item.model_dump(mode="json") for item in reactions],
        },
    )
    return next((item for item in reactions if item.emoji == payload.emoji.strip()), reactions[0])


@router.delete(
    "/channels/{channel_id}/messages/{message_id}/reactions/{emoji:path}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def destroy(
    channel_id: UUID,
    message_id: UUID,
    emoji: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    try:
        removed = await remove_reaction(
            session,
            channel_id=channel_id,
            message_id=message_id,
            user_id=user.id,
            emoji=unquote(emoji),
        )
        reactions = (
            await reactions_for_message(
                session,
                channel_id=channel_id,
                message_id=message_id,
                user_id=user.id,
            )
            if removed is not None
            else []
        )
    except (ChannelError, MessageError) as exc:
        await session.rollback()
        raise _error(exc) from None
    workspace_id = removed.workspace_id if removed is not None else None
    await session.commit()
    if workspace_id is not None:
        await publish_event(
            workspace_id,
            "channel",
            channel_id,
            {
                "type": "message.reaction",
                "message_id": str(message_id),
                "reactions": [item.model_dump(mode="json") for item in reactions],
            },
        )


@router.post("/channels/{channel_id}/read", response_model=ChannelUnreadOut)
async def read_channel(
    channel_id: UUID,
    payload: MessageReadCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChannelUnreadOut:
    try:
        read = await mark_channel_read(
            session,
            channel_id=channel_id,
            message_id=payload.message_id,
            user_id=user.id,
        )
        channel = await unread_for_channel(session, channel_id=channel_id, user_id=user.id)
    except (ChannelError, MessageError) as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    await publish_event(
        read.workspace_id,
        "channel",
        channel_id,
        {
            "type": "read.ack",
            "channel_id": str(channel_id),
            "user_id": str(user.id),
            "last_read_message_id": str(read.last_read_message_id),
        },
    )
    return channel


@router.get("/channels/{channel_id}/unread", response_model=ChannelUnreadOut)
async def show_unread(
    channel_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChannelUnreadOut:
    try:
        return await unread_for_channel(session, channel_id=channel_id, user_id=user.id)
    except (ChannelError, MessageError) as exc:
        raise _error(exc) from None


@router.get("/workspaces/{workspace_id}/unread", response_model=list[ChannelUnreadOut])
async def workspace_unread(
    ctx: WorkspaceContext = Depends(require_workspace_role()),
    session: AsyncSession = Depends(get_session),
) -> list[ChannelUnreadOut]:
    return await unread_for_workspace(session, workspace_id=ctx.workspace_id, user_id=ctx.user.id)
