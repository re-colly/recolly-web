from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import clear_workspace_context, set_request_context
from app.models.membership import Membership
from app.models.memory import MemoryItem
from app.models.message import Message, PrivateConversation, PrivateMessage, Share
from app.models.user import User
from app.services.redaction import redact_secrets


class PrivateChatError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail


async def create_conversation(
    session: AsyncSession, *, workspace_id: UUID, user_id: UUID, title: str | None
) -> PrivateConversation:
    await set_request_context(session, user_id=user_id, workspace_id=workspace_id)
    conversation = PrivateConversation(workspace_id=workspace_id, user_id=user_id, title=title)
    session.add(conversation)
    await session.flush()
    return conversation


async def list_conversations(
    session: AsyncSession, *, workspace_id: UUID, user_id: UUID
) -> list[PrivateConversation]:
    await set_request_context(session, user_id=user_id, workspace_id=workspace_id)
    rows = await session.execute(
        select(PrivateConversation)
        .where(
            PrivateConversation.workspace_id == workspace_id,
            PrivateConversation.user_id == user_id,
        )
        .order_by(PrivateConversation.created_at.desc())
    )
    return list(rows.scalars().all())


async def get_conversation(
    session: AsyncSession, *, conversation_id: UUID, user_id: UUID
) -> PrivateConversation:
    await clear_workspace_context(session)
    await set_request_context(session, user_id=user_id)
    conversation = await session.scalar(
        select(PrivateConversation).where(
            PrivateConversation.id == conversation_id,
            PrivateConversation.user_id == user_id,
        )
    )
    if conversation is None:
        raise PrivateChatError(404, "conversation not found")
    await set_request_context(session, user_id=user_id, workspace_id=conversation.workspace_id)
    membership = await session.scalar(
        select(Membership.id).where(
            Membership.workspace_id == conversation.workspace_id,
            Membership.user_id == user_id,
        )
    )
    if membership is None:
        raise PrivateChatError(404, "conversation not found")
    return conversation


async def list_messages(session: AsyncSession, *, conversation_id: UUID) -> list[PrivateMessage]:
    rows = await session.execute(
        select(PrivateMessage)
        .where(PrivateMessage.conversation_id == conversation_id)
        .order_by(PrivateMessage.created_at, PrivateMessage.id)
    )
    return list(rows.scalars().all())


async def post_message(
    session: AsyncSession,
    *,
    conversation: PrivateConversation,
    user: User,
    body: str,
) -> PrivateMessage:
    message = PrivateMessage(
        workspace_id=conversation.workspace_id,
        conversation_id=conversation.id,
        user_id=user.id,
        role="user",
        body=redact_secrets(body).text,
        citations=[],
        status="complete",
    )
    session.add(message)
    await session.flush()
    return message


async def delete_conversation(
    session: AsyncSession, *, conversation_id: UUID, user_id: UUID
) -> list[tuple[UUID, UUID, UUID]]:
    """Delete a private conversation and every copied message/memory from its shares.

    Returns ``(workspace_id, channel_id, message_id)`` tuples for copied channel messages
    removed with the conversation so the route can notify subscribers.
    """
    conversation = await get_conversation(session, conversation_id=conversation_id, user_id=user_id)
    shares = list(
        (
            await session.scalars(
                select(Share).where(Share.source_conversation_id == conversation.id)
            )
        ).all()
    )
    share_ids = [share.id for share in shares]
    copied_ids = [UUID(value) for share in shares for value in (share.copied_message_ids or [])]
    removed_messages: list[tuple[UUID, UUID, UUID]] = []
    if copied_ids:
        rows = await session.execute(
            select(Message.id, Message.channel_id).where(Message.id.in_(copied_ids))
        )
        removed_messages = [
            (conversation.workspace_id, row.channel_id, row.id) for row in rows.all()
        ]
        await session.execute(delete(Message).where(Message.id.in_(copied_ids)))
    if share_ids:
        await session.execute(
            delete(MemoryItem).where(
                MemoryItem.source_type == "share",
                MemoryItem.source_id.in_(share_ids),
            )
        )
        await session.execute(delete(Share).where(Share.id.in_(share_ids)))
    await session.delete(conversation)
    await session.flush()
    return removed_messages
