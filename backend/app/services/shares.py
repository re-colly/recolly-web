from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import set_request_context
from app.models.channel import Channel
from app.models.membership import Membership
from app.models.memory import MemoryItem
from app.models.message import Message, PrivateConversation, PrivateMessage, Share
from app.services.channels import ChannelError, assert_channel_access, require_channel_member
from app.services.chunking import MemoryChunk
from app.services.memory import index_memory
from app.services.providers.base import LLMProvider
from app.services.redaction import redact_secrets


class ShareError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail


async def share_conversation(
    session: AsyncSession,
    *,
    conversation: PrivateConversation,
    message_ids: list[UUID],
    target_scope_type: str,
    target_scope_id: UUID,
    shared_by: UUID,
    provider: LLMProvider | None = None,
    index_content: bool = True,
) -> Share:
    unique_ids = list(dict.fromkeys(message_ids))
    rows = await session.execute(
        select(PrivateMessage)
        .where(
            PrivateMessage.conversation_id == conversation.id,
            PrivateMessage.id.in_(unique_ids),
        )
        .order_by(PrivateMessage.created_at, PrivateMessage.id)
    )
    messages = list(rows.scalars().all())
    if len(messages) != len(unique_ids):
        raise ShareError(400, "one or more messages were not found in this conversation")

    channel: Channel | None = None
    if target_scope_type == "channel":
        try:
            channel = await assert_channel_access(session, target_scope_id, shared_by)
            await require_channel_member(session, channel, shared_by)
        except ChannelError as exc:
            raise ShareError(exc.status_code, exc.detail) from None
        if channel.workspace_id != conversation.workspace_id:
            raise ShareError(400, "target channel belongs to another workspace")
        if channel.archived_at is not None:
            raise ShareError(409, "target channel is archived")
    elif target_scope_type == "workspace":
        if target_scope_id != conversation.workspace_id:
            raise ShareError(400, "target workspace does not match conversation")
        await set_request_context(
            session, user_id=shared_by, workspace_id=conversation.workspace_id
        )
        membership = await session.scalar(
            select(Membership).where(
                Membership.workspace_id == conversation.workspace_id,
                Membership.user_id == shared_by,
            )
        )
        if membership is None:
            raise ShareError(404, "not found")
    else:
        raise ShareError(422, "invalid target scope")

    share = Share(
        workspace_id=conversation.workspace_id,
        source_conversation_id=conversation.id,
        source_message_ids=[str(message_id) for message_id in unique_ids],
        copied_message_ids=[],
        target_scope_type=target_scope_type,
        target_scope_id=target_scope_id,
        shared_by=shared_by,
    )
    session.add(share)
    await session.flush()

    shared_bodies = [redact_secrets(message.body).text for message in messages]
    copied: list[Message] = []
    if channel is not None:
        for index, private_message in enumerate(messages):
            message = Message(
                workspace_id=conversation.workspace_id,
                channel_id=channel.id,
                author_id=shared_by,
                author_type="agent" if private_message.role == "assistant" else "user",
                client_id=f"share-{share.id}-{index}",
                body=shared_bodies[index],
                citations=[],
                status="complete",
            )
            session.add(message)
            copied.append(message)
        await session.flush()
        share.copied_message_ids = [str(message.id) for message in copied]

    if index_content:
        chunks = [MemoryChunk(content=body) for body in shared_bodies]
        await index_memory(
            session,
            chunks,
            workspace_id=conversation.workspace_id,
            scope_type=target_scope_type,
            scope_id=target_scope_id,
            source_type="share",
            source_id=share.id,
            author_id=shared_by,
            provider=provider,
        )
    await session.flush()
    return share


async def unshare(session: AsyncSession, *, share_id: UUID, user_id: UUID) -> None:
    await set_request_context(session, user_id=user_id)
    share = await session.scalar(
        select(Share).where(Share.id == share_id, Share.shared_by == user_id).with_for_update()
    )
    if share is None:
        raise ShareError(404, "share not found")
    await set_request_context(session, user_id=user_id, workspace_id=share.workspace_id)
    copied_ids = share.copied_message_ids or []
    if copied_ids:
        await session.execute(
            delete(Message).where(Message.id.in_([UUID(value) for value in copied_ids]))
        )
    await session.execute(
        delete(MemoryItem).where(
            MemoryItem.source_type == "share", MemoryItem.source_id == share.id
        )
    )
    await session.delete(share)
    await session.flush()
