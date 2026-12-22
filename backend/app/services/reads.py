from __future__ import annotations

from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import set_request_context
from app.core.security import utcnow
from app.models.channel import Channel
from app.models.message import Message
from app.models.reaction import ChannelRead
from app.schemas.message import ChannelUnreadOut
from app.services.channels import assert_channel_access, visible_channel_ids
from app.services.messages import MessageError


async def mark_channel_read(
    session: AsyncSession,
    *,
    channel_id: UUID,
    message_id: UUID,
    user_id: UUID,
) -> ChannelRead:
    channel = await assert_channel_access(session, channel_id, user_id)
    await set_request_context(session, user_id=user_id, workspace_id=channel.workspace_id)
    message = await session.scalar(
        select(Message).where(
            Message.id == message_id,
            Message.channel_id == channel.id,
            Message.deleted_at.is_(None),
        )
    )
    if message is None:
        raise MessageError(404, "message not found")
    read = await session.scalar(
        select(ChannelRead).where(
            ChannelRead.channel_id == channel.id,
            ChannelRead.user_id == user_id,
        )
    )
    if read is None:
        read = ChannelRead(
            workspace_id=channel.workspace_id,
            channel_id=channel.id,
            user_id=user_id,
            last_read_message_id=message.id,
        )
        session.add(read)
    else:
        current_id = read.last_read_message_id
        should_advance = True
        if current_id is not None and current_id != message.id:
            current = await session.scalar(
                select(Message).where(
                    Message.id == current_id,
                    Message.channel_id == channel.id,
                )
            )
            if current is not None and (message.created_at, message.id) <= (
                current.created_at,
                current.id,
            ):
                should_advance = False
        if should_advance:
            read.last_read_message_id = message.id
            read.updated_at = utcnow()
    await session.flush()
    return read


async def _unread_for_channel(
    session: AsyncSession,
    *,
    channel: Channel,
    user_id: UUID,
) -> ChannelUnreadOut:
    await set_request_context(session, user_id=user_id, workspace_id=channel.workspace_id)
    read = await session.scalar(
        select(ChannelRead).where(
            ChannelRead.channel_id == channel.id,
            ChannelRead.user_id == user_id,
        )
    )
    conditions = [
        Message.channel_id == channel.id,
        Message.workspace_id == channel.workspace_id,
        Message.deleted_at.is_(None),
        Message.author_id != user_id,
    ]
    last_read_id = read.last_read_message_id if read is not None else None
    if last_read_id is not None:
        cursor = await session.scalar(
            select(Message).where(
                Message.id == last_read_id,
                Message.channel_id == channel.id,
            )
        )
        if cursor is not None:
            conditions.append(
                or_(
                    Message.created_at > cursor.created_at,
                    and_(
                        Message.created_at == cursor.created_at,
                        Message.id > cursor.id,
                    ),
                )
            )
    unread_count = await session.scalar(
        select(func.count()).select_from(Message).where(*conditions)
    )
    return ChannelUnreadOut(
        channel_id=channel.id,
        unread_count=int(unread_count or 0),
        last_read_message_id=last_read_id,
    )


async def unread_for_channel(
    session: AsyncSession, *, channel_id: UUID, user_id: UUID
) -> ChannelUnreadOut:
    channel = await assert_channel_access(session, channel_id, user_id)
    return await _unread_for_channel(session, channel=channel, user_id=user_id)


async def unread_for_workspace(
    session: AsyncSession, *, workspace_id: UUID, user_id: UUID
) -> list[ChannelUnreadOut]:
    await set_request_context(session, user_id=user_id, workspace_id=workspace_id)
    channel_ids = await visible_channel_ids(session, workspace_id, user_id)
    if not channel_ids:
        return []
    channels = (
        await session.execute(
            select(Channel)
            .where(Channel.id.in_(channel_ids), Channel.archived_at.is_(None))
            .order_by(Channel.created_at, Channel.id)
        )
    ).scalars()
    return [
        await _unread_for_channel(session, channel=channel, user_id=user_id) for channel in channels
    ]
