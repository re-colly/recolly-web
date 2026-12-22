from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, get_current_user, require_workspace_role
from app.core.db import get_session
from app.models.channel import Channel
from app.models.user import User
from app.schemas.channel import (
    ChannelCreate,
    ChannelMemberAdd,
    ChannelMemberOut,
    ChannelOut,
    ChannelUpdate,
)
from app.services.channels import (
    ChannelError,
    add_channel_member,
    assert_channel_access,
    channel_membership,
    create_channel,
    join_channel,
    leave_channel,
    list_channels,
    remove_channel_member,
    require_channel_admin,
    update_channel,
)

router = APIRouter(tags=["channels"])


async def _out(session: AsyncSession, channels: list[Channel], user_id: UUID) -> list[ChannelOut]:
    members = await channel_membership(session, [channel.id for channel in channels], user_id)
    result = []
    for channel in channels:
        joined, count = members.get(channel.id, (False, 0))
        result.append(
            ChannelOut.model_validate(channel).model_copy(
                update={"is_member": joined, "member_count": count}
            )
        )
    return result


def _error(exc: ChannelError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.post(
    "/workspaces/{workspace_id}/channels",
    response_model=ChannelOut,
    status_code=status.HTTP_201_CREATED,
)
async def create(
    payload: ChannelCreate,
    ctx: WorkspaceContext = Depends(require_workspace_role("owner", "admin")),
    session: AsyncSession = Depends(get_session),
) -> ChannelOut:
    try:
        channel = await create_channel(
            session,
            workspace_id=ctx.workspace_id,
            created_by=ctx.user.id,
            name=payload.name,
            visibility=payload.visibility,
        )
    except ChannelError as exc:
        await session.rollback()
        raise _error(exc) from None
    result = (await _out(session, [channel], ctx.user.id))[0]
    await session.commit()
    return result


@router.get("/workspaces/{workspace_id}/channels", response_model=list[ChannelOut])
async def index(
    ctx: WorkspaceContext = Depends(require_workspace_role()),
    session: AsyncSession = Depends(get_session),
) -> list[ChannelOut]:
    channels = await list_channels(session, ctx.workspace_id, ctx.user.id)
    return await _out(session, channels, ctx.user.id)


@router.get("/channels/{channel_id}", response_model=ChannelOut)
async def show(
    channel_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChannelOut:
    try:
        channel = await assert_channel_access(session, channel_id, user.id)
    except ChannelError as exc:
        raise _error(exc) from None
    return (await _out(session, [channel], user.id))[0]


@router.patch("/channels/{channel_id}", response_model=ChannelOut)
async def update(
    channel_id: UUID,
    payload: ChannelUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChannelOut:
    try:
        channel = await assert_channel_access(session, channel_id, user.id)
        await require_channel_admin(session, channel.workspace_id, user.id)
        channel = await update_channel(
            session,
            channel=channel,
            name=payload.name,
            visibility=payload.visibility,
            archived=payload.archived,
        )
        if payload.visibility == "restricted":
            # Otherwise the admin could lock themselves out.
            await join_channel(session, channel=channel, user_id=user.id)
    except ChannelError as exc:
        await session.rollback()
        raise _error(exc) from None
    result = (await _out(session, [channel], user.id))[0]
    await session.commit()
    return result


@router.post("/channels/{channel_id}/join", response_model=ChannelOut)
async def join(
    channel_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChannelOut:
    try:
        # Restricted channels are "not found" here unless you were already added.
        channel = await assert_channel_access(session, channel_id, user.id)
        if channel.archived_at is not None:
            raise ChannelError(409, "channel is archived")
        await join_channel(session, channel=channel, user_id=user.id)
    except ChannelError as exc:
        await session.rollback()
        raise _error(exc) from None
    result = (await _out(session, [channel], user.id))[0]
    await session.commit()
    return result


@router.post("/channels/{channel_id}/leave", response_model=ChannelOut)
async def leave(
    channel_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChannelOut:
    try:
        channel = await assert_channel_access(session, channel_id, user.id)
        await leave_channel(session, channel=channel, user_id=user.id)
    except ChannelError as exc:
        await session.rollback()
        raise _error(exc) from None
    result = (await _out(session, [channel], user.id))[0]
    await session.commit()
    return result


@router.post(
    "/channels/{channel_id}/members",
    response_model=ChannelMemberOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_member(
    channel_id: UUID,
    payload: ChannelMemberAdd,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChannelMemberOut:
    try:
        channel = await assert_channel_access(session, channel_id, user.id)
        await require_channel_admin(session, channel.workspace_id, user.id)
        member = await add_channel_member(session, channel=channel, target_user_id=payload.user_id)
    except ChannelError as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    return ChannelMemberOut(user_id=member.user_id)


@router.delete("/channels/{channel_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    channel_id: UUID,
    user_id: UUID,
    actor: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    try:
        channel = await assert_channel_access(session, channel_id, actor.id)
        await require_channel_admin(session, channel.workspace_id, actor.id)
        await remove_channel_member(session, channel=channel, target_user_id=user_id)
    except ChannelError as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
