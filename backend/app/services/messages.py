from __future__ import annotations

from uuid import UUID

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import clear_workspace_context, set_request_context
from app.core.security import utcnow
from app.models.channel import Channel
from app.models.membership import Membership
from app.models.memory import MemoryItem
from app.models.message import Message
from app.models.reaction import MessageFeedback
from app.models.user import User
from app.services.channels import assert_channel_access, require_channel_member
from app.services.redaction import redact_secrets


class MessageError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail


async def post_message(
    session: AsyncSession,
    *,
    channel: Channel,
    author: User,
    client_id: str | None,
    body: str,
    thread_root_id: UUID | None = None,
) -> tuple[Message, bool]:
    if channel.archived_at is not None:
        raise MessageError(409, "channel is archived")
    await set_request_context(session, user_id=author.id, workspace_id=channel.workspace_id)
    await require_channel_member(session, channel, author.id)
    if client_id:
        existing = await session.scalar(
            select(Message).where(
                Message.channel_id == channel.id,
                Message.author_id == author.id,
                Message.client_id == client_id,
            )
        )
        if existing is not None:
            return existing, False
    if thread_root_id is not None:
        root = await session.scalar(
            select(Message).where(
                Message.id == thread_root_id,
                Message.channel_id == channel.id,
                Message.deleted_at.is_(None),
            )
        )
        if root is None:
            raise MessageError(404, "thread root not found")
        # Threads are one level deep: replying to a reply joins the same root thread.
        thread_root_id = root.thread_root_id or root.id
    redacted = redact_secrets(body)
    message = Message(
        workspace_id=channel.workspace_id,
        channel_id=channel.id,
        thread_root_id=thread_root_id,
        author_id=author.id,
        author_type="user",
        client_id=client_id,
        body=redacted.text,
        citations=[],
        status="complete",
    )
    session.add(message)
    await session.flush()
    return message, True


async def list_messages(
    session: AsyncSession,
    *,
    channel: Channel,
    after: UUID | None,
    limit: int,
    thread_root_id: UUID | None = None,
    before: UUID | None = None,
    latest: bool = False,
    include_root: bool = False,
) -> list[Message]:
    """Messages oldest first. ``before`` or ``latest`` pages back from the newest."""
    await set_request_context(session, workspace_id=channel.workspace_id)
    conditions = [Message.channel_id == channel.id, Message.deleted_at.is_(None)]
    if thread_root_id is not None:
        in_thread = Message.thread_root_id == thread_root_id
        conditions.append(
            or_(in_thread, Message.id == thread_root_id) if include_root else in_thread
        )
    if after is not None:
        cursor = await session.scalar(
            select(Message).where(Message.id == after, Message.channel_id == channel.id)
        )
        if cursor is None:
            raise MessageError(404, "cursor not found")
        conditions.append(
            or_(
                Message.created_at > cursor.created_at,
                and_(Message.created_at == cursor.created_at, Message.id > cursor.id),
            )
        )
    size = min(max(limit, 1), 50)
    if before is not None:
        cursor = await session.scalar(
            select(Message).where(Message.id == before, Message.channel_id == channel.id)
        )
        if cursor is None:
            raise MessageError(404, "cursor not found")
        conditions.append(
            or_(
                Message.created_at < cursor.created_at,
                and_(Message.created_at == cursor.created_at, Message.id < cursor.id),
            )
        )
    if before is not None or latest:
        newest = await session.execute(
            select(Message)
            .where(*conditions)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(size)
        )
        return list(reversed(newest.scalars().all()))
    rows = await session.execute(
        select(Message)
        .where(*conditions)
        .order_by(Message.created_at, Message.id)
        .limit(size)
    )
    return list(rows.scalars().all())


async def get_message_for_author(session: AsyncSession, message_id: UUID, user_id: UUID) -> Message:
    await set_request_context(session, user_id=user_id)
    message = await session.scalar(select(Message).where(Message.id == message_id))
    if message is None or message.author_id != user_id or message.deleted_at is not None:
        raise MessageError(404, "message not found")
    await set_request_context(session, user_id=user_id, workspace_id=message.workspace_id)
    return message


async def edit_message(
    session: AsyncSession, *, message_id: UUID, user_id: UUID, body: str
) -> Message:
    message = await get_message_for_author(session, message_id, user_id)
    message.body = redact_secrets(body).text
    message.edited_at = utcnow()
    await session.execute(
        delete(MemoryItem).where(
            MemoryItem.source_type == "message", MemoryItem.source_id == message.id
        )
    )
    await session.flush()
    return message


async def delete_message(session: AsyncSession, *, message_id: UUID, user_id: UUID) -> Message:
    message = await get_message_for_author(session, message_id, user_id)
    message.deleted_at = utcnow()
    message.body = ""
    await session.execute(
        delete(MemoryItem).where(
            MemoryItem.source_type == "message", MemoryItem.source_id == message.id
        )
    )
    await session.flush()
    return message


async def start_retry(session: AsyncSession, *, message_id: UUID, user_id: UUID) -> Message:
    """Reset a failed channel answer so the agent can try again for this person."""
    channel_id = await find_message_channel(session, message_id, user_id)
    channel = await assert_channel_access(session, channel_id, user_id)
    if channel.archived_at is not None:
        raise MessageError(409, "channel is archived")
    await require_channel_member(session, channel, user_id)
    message = await session.scalar(
        select(Message)
        .where(Message.id == message_id, Message.deleted_at.is_(None))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if message is None:
        raise MessageError(404, "message not found")
    if message.author_type != "agent" or message.status != "failed":
        raise MessageError(409, "only a failed answer can be retried")
    question = None
    if message.trigger_message_id is not None:
        question = await session.scalar(
            select(Message.id).where(
                Message.id == message.trigger_message_id, Message.deleted_at.is_(None)
            )
        )
    if question is None:
        raise MessageError(409, "this answer can't be retried; please ask again")
    # The retry runs with this person's access and keys, as if they had asked.
    message.author_id = user_id
    message.body = ""
    message.citations = []
    message.key_used = None
    message.trace = None
    message.status = "streaming"
    await session.flush()
    return message


async def rate_message(
    session: AsyncSession, *, message_id: UUID, user_id: UUID, rating: str | None
) -> Message:
    channel_id = await find_message_channel(session, message_id, user_id)
    channel = await assert_channel_access(session, channel_id, user_id)
    message = await session.scalar(
        select(Message).where(
            Message.id == message_id,
            Message.channel_id == channel.id,
            Message.deleted_at.is_(None),
        )
    )
    if message is None:
        raise MessageError(404, "message not found")
    if message.author_type != "agent" or message.status != "complete":
        raise MessageError(409, "only finished agent answers can be rated")
    if rating is None:
        await session.execute(
            delete(MessageFeedback).where(
                MessageFeedback.message_id == message.id, MessageFeedback.user_id == user_id
            )
        )
    else:
        await session.execute(
            insert(MessageFeedback)
            .values(
                workspace_id=message.workspace_id,
                message_id=message.id,
                user_id=user_id,
                rating=rating,
            )
            .on_conflict_do_update(
                index_elements=["message_id", "user_id"], set_={"rating": rating}
            )
        )
    return message


async def find_message_channel(session: AsyncSession, message_id: UUID, user_id: UUID) -> UUID:
    """Find a message's channel among the workspaces this person belongs to."""
    await clear_workspace_context(session)
    await set_request_context(session, user_id=user_id)
    workspace_ids = (
        await session.scalars(select(Membership.workspace_id).where(Membership.user_id == user_id))
    ).all()
    for workspace_id in workspace_ids:
        # Row level security only shows messages of the current workspace.
        await set_request_context(session, workspace_id=workspace_id)
        channel_id = await session.scalar(
            select(Message.channel_id).where(Message.id == message_id)
        )
        if channel_id is not None:
            return channel_id
    raise MessageError(404, "message not found")


async def feedback_map(
    session: AsyncSession, *, message_ids: list[UUID], user_id: UUID
) -> dict[UUID, str]:
    if not message_ids:
        return {}
    rows = await session.execute(
        select(MessageFeedback.message_id, MessageFeedback.rating).where(
            MessageFeedback.message_id.in_(message_ids), MessageFeedback.user_id == user_id
        )
    )
    return {message_id: rating for message_id, rating in rows.all()}
