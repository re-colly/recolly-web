from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import set_request_context
from app.models.channel import Channel
from app.models.message import Message
from app.models.reaction import MessageReaction
from app.schemas.message import ReactionOut
from app.services.channels import assert_channel_access
from app.services.messages import MessageError


def _clean_emoji(emoji: str) -> str:
    value = emoji.strip()
    if not value or len(value) > 32:
        raise MessageError(422, "emoji must be between 1 and 32 characters")
    return value


async def _channel_message(
    session: AsyncSession, *, channel_id: UUID, message_id: UUID, user_id: UUID
) -> tuple[Channel, Message]:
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
    return channel, message


async def add_reaction(
    session: AsyncSession,
    *,
    channel_id: UUID,
    message_id: UUID,
    user_id: UUID,
    emoji: str,
) -> MessageReaction:
    channel, message = await _channel_message(
        session, channel_id=channel_id, message_id=message_id, user_id=user_id
    )
    value = _clean_emoji(emoji)
    existing = await session.scalar(
        select(MessageReaction).where(
            MessageReaction.message_id == message.id,
            MessageReaction.user_id == user_id,
            MessageReaction.emoji == value,
        )
    )
    if existing is not None:
        return existing
    reaction = MessageReaction(
        workspace_id=channel.workspace_id,
        message_id=message.id,
        user_id=user_id,
        emoji=value,
    )
    session.add(reaction)
    await session.flush()
    return reaction


async def remove_reaction(
    session: AsyncSession,
    *,
    channel_id: UUID,
    message_id: UUID,
    user_id: UUID,
    emoji: str,
) -> MessageReaction | None:
    _, message = await _channel_message(
        session, channel_id=channel_id, message_id=message_id, user_id=user_id
    )
    value = _clean_emoji(emoji)
    reaction = await session.scalar(
        select(MessageReaction).where(
            MessageReaction.message_id == message.id,
            MessageReaction.user_id == user_id,
            MessageReaction.emoji == value,
        )
    )
    if reaction is None:
        return None
    await session.delete(reaction)
    await session.flush()
    return reaction


def _summaries(rows: list[MessageReaction]) -> list[ReactionOut]:
    grouped: dict[str, list[UUID]] = {}
    for row in rows:
        grouped.setdefault(row.emoji, []).append(row.user_id)
    return [
        ReactionOut(emoji=emoji, count=len(user_ids), user_ids=user_ids)
        for emoji, user_ids in grouped.items()
    ]


async def reactions_for_message(
    session: AsyncSession,
    *,
    channel_id: UUID,
    message_id: UUID,
    user_id: UUID,
) -> list[ReactionOut]:
    _, message = await _channel_message(
        session, channel_id=channel_id, message_id=message_id, user_id=user_id
    )
    rows = await session.execute(
        select(MessageReaction)
        .where(MessageReaction.message_id == message.id)
        .order_by(MessageReaction.created_at, MessageReaction.id)
    )
    return _summaries(list(rows.scalars().all()))


async def reaction_map(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    message_ids: list[UUID],
) -> dict[UUID, list[ReactionOut]]:
    if not message_ids:
        return {}
    await set_request_context(session, workspace_id=workspace_id)
    rows = await session.execute(
        select(MessageReaction)
        .where(
            MessageReaction.workspace_id == workspace_id,
            MessageReaction.message_id.in_(message_ids),
        )
        .order_by(MessageReaction.created_at, MessageReaction.id)
    )
    grouped: dict[UUID, list[MessageReaction]] = {}
    for row in rows.scalars().all():
        grouped.setdefault(row.message_id, []).append(row)
    return {message_id: _summaries(items) for message_id, items in grouped.items()}
