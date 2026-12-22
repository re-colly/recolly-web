from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import clear_workspace_context, set_request_context
from app.core.security import utcnow
from app.models.channel import Channel, ChannelMember
from app.models.membership import Membership


class ChannelError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail


async def visible_channel_ids(
    session: AsyncSession, workspace_id: UUID, user_id: UUID
) -> set[UUID]:
    await set_request_context(session, user_id=user_id, workspace_id=workspace_id)
    rows = await session.execute(
        select(Channel.id)
        .outerjoin(
            ChannelMember,
            (ChannelMember.channel_id == Channel.id) & (ChannelMember.user_id == user_id),
        )
        .where(
            Channel.workspace_id == workspace_id,
            or_(Channel.visibility == "public", ChannelMember.user_id == user_id),
        )
    )
    return set(rows.scalars().all())


async def shared_channel_ids(
    session: AsyncSession, workspace_id: UUID, channel_id: UUID
) -> set[UUID]:
    """Channels that everyone who can read ``channel_id`` can read too."""
    rows = await session.scalars(
        select(Channel.id).where(
            Channel.workspace_id == workspace_id,
            or_(Channel.visibility == "public", Channel.id == channel_id),
        )
    )
    return set(rows.all())


async def create_channel(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    created_by: UUID,
    name: str,
    visibility: str,
) -> Channel:
    await set_request_context(session, workspace_id=workspace_id)
    existing = await session.scalar(
        select(Channel).where(Channel.workspace_id == workspace_id, Channel.name == name)
    )
    if existing is not None:
        raise ChannelError(409, "channel name already exists")
    channel = Channel(
        workspace_id=workspace_id,
        name=name,
        visibility=visibility,
        created_by=created_by,
    )
    session.add(channel)
    await session.flush()
    await join_channel(session, channel=channel, user_id=created_by)
    return channel


async def join_channel(session: AsyncSession, *, channel: Channel, user_id: UUID) -> None:
    """Add someone who can already see the channel. Joining twice is fine."""
    await session.execute(
        insert(ChannelMember)
        .values(workspace_id=channel.workspace_id, channel_id=channel.id, user_id=user_id)
        .on_conflict_do_nothing(index_elements=["channel_id", "user_id"])
    )


async def join_default_channel(session: AsyncSession, *, workspace_id: UUID, user_id: UUID) -> None:
    """New workspace members start in its first public channel."""
    channel = await session.scalar(
        select(Channel)
        .where(
            Channel.workspace_id == workspace_id,
            Channel.visibility == "public",
            Channel.archived_at.is_(None),
        )
        .order_by(Channel.created_at, Channel.id)
        .limit(1)
    )
    if channel is not None:
        await join_channel(session, channel=channel, user_id=user_id)


async def is_channel_member(session: AsyncSession, channel_id: UUID, user_id: UUID) -> bool:
    row = await session.scalar(
        select(ChannelMember.id).where(
            ChannelMember.channel_id == channel_id, ChannelMember.user_id == user_id
        )
    )
    return row is not None


async def require_channel_member(session: AsyncSession, channel: Channel, user_id: UUID) -> None:
    """Public channels can be read by the whole workspace, but posting needs membership."""
    if not await is_channel_member(session, channel.id, user_id):
        raise ChannelError(403, "join this channel to post in it")


async def leave_channel(session: AsyncSession, *, channel: Channel, user_id: UUID) -> None:
    if channel.visibility == "restricted":
        # Lock the channel so two people can't both leave as the "other" member.
        await session.execute(select(Channel.id).where(Channel.id == channel.id).with_for_update())
        others = await session.scalar(
            select(func.count())
            .select_from(ChannelMember)
            .where(ChannelMember.channel_id == channel.id, ChannelMember.user_id != user_id)
        )
        if not others:
            raise ChannelError(409, "you are the only member; archive the channel instead")
    await session.execute(
        delete(ChannelMember).where(
            ChannelMember.channel_id == channel.id, ChannelMember.user_id == user_id
        )
    )


async def channel_membership(
    session: AsyncSession, channel_ids: list[UUID], user_id: UUID
) -> dict[UUID, tuple[bool, int]]:
    """For each channel: whether this person is in it, and how many people are."""
    rows = await session.execute(
        select(
            ChannelMember.channel_id,
            func.bool_or(ChannelMember.user_id == user_id),
            func.count(),
        )
        .where(ChannelMember.channel_id.in_(channel_ids))
        .group_by(ChannelMember.channel_id)
    )
    return {channel_id: (joined, count) for channel_id, joined, count in rows.all()}


async def list_channels(session: AsyncSession, workspace_id: UUID, user_id: UUID) -> list[Channel]:
    ids = await visible_channel_ids(session, workspace_id, user_id)
    if not ids:
        return []
    rows = await session.execute(
        select(Channel).where(Channel.id.in_(ids)).order_by(Channel.created_at)
    )
    return list(rows.scalars().all())


async def assert_channel_access(session: AsyncSession, channel_id: UUID, user_id: UUID) -> Channel:
    """Resolve a channel by id and enforce workspace membership plus visibility."""
    await clear_workspace_context(session)
    await set_request_context(session, user_id=user_id)
    channel = await session.scalar(select(Channel).where(Channel.id == channel_id))
    if channel is None:
        raise ChannelError(404, "channel not found")
    await set_request_context(session, user_id=user_id, workspace_id=channel.workspace_id)
    membership = await session.scalar(
        select(Membership.id).where(
            Membership.workspace_id == channel.workspace_id,
            Membership.user_id == user_id,
        )
    )
    if membership is None:
        raise ChannelError(404, "channel not found")
    if channel.visibility == "restricted":
        member = await session.scalar(
            select(ChannelMember).where(
                ChannelMember.channel_id == channel.id, ChannelMember.user_id == user_id
            )
        )
        if member is None:
            raise ChannelError(404, "channel not found")
    return channel


async def require_channel_admin(session: AsyncSession, workspace_id: UUID, user_id: UUID) -> str:
    await set_request_context(session, user_id=user_id, workspace_id=workspace_id)
    membership = await session.scalar(
        select(Membership).where(
            Membership.workspace_id == workspace_id, Membership.user_id == user_id
        )
    )
    if membership is None:
        raise ChannelError(404, "not found")
    if membership.role not in {"owner", "admin"}:
        raise ChannelError(403, "forbidden")
    return membership.role


async def update_channel(
    session: AsyncSession,
    *,
    channel: Channel,
    name: str | None,
    visibility: str | None,
    archived: bool | None,
) -> Channel:
    if name is not None and name != channel.name:
        duplicate = await session.scalar(
            select(Channel).where(
                Channel.workspace_id == channel.workspace_id,
                Channel.name == name,
                Channel.id != channel.id,
            )
        )
        if duplicate is not None:
            raise ChannelError(409, "channel name already exists")
        channel.name = name
    if visibility is not None:
        channel.visibility = visibility
    if archived is not None:
        channel.archived_at = utcnow() if archived else None
    await session.flush()
    return channel


async def add_channel_member(
    session: AsyncSession, *, channel: Channel, target_user_id: UUID
) -> ChannelMember:
    workspace_member = await session.scalar(
        select(Membership).where(
            Membership.workspace_id == channel.workspace_id,
            Membership.user_id == target_user_id,
        )
    )
    if workspace_member is None:
        raise ChannelError(404, "user is not a workspace member")
    existing = await session.scalar(
        select(ChannelMember).where(
            ChannelMember.channel_id == channel.id,
            ChannelMember.user_id == target_user_id,
        )
    )
    if existing is not None:
        raise ChannelError(409, "already a channel member")
    member = ChannelMember(
        workspace_id=channel.workspace_id, channel_id=channel.id, user_id=target_user_id
    )
    session.add(member)
    await session.flush()
    return member


async def remove_channel_member(
    session: AsyncSession, *, channel: Channel, target_user_id: UUID
) -> None:
    member = await session.scalar(
        select(ChannelMember).where(
            ChannelMember.channel_id == channel.id,
            ChannelMember.user_id == target_user_id,
        )
    )
    if member is None:
        raise ChannelError(404, "channel member not found")
    await session.delete(member)
    await session.flush()
