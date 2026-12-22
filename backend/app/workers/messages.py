from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from sqlalchemy import select

from app.core.db import SessionLocal, engine, set_request_context
from app.models.memory import MemoryItem
from app.models.message import Message
from app.services.chunking import chunk_text
from app.services.decision_alerts import check_message
from app.services.memory import index_memory
from app.services.providers.base import NoProviderKeyError, ProviderError

logger = logging.getLogger(__name__)


async def index_channel_message(
    workspace_id: UUID,
    channel_id: UUID,
    message_id: UUID,
    author_id: UUID,
) -> None:
    """Index one channel message into permissioned shared memory.

    If no embedding provider key is available, the message simply stays in chat;
    indexing is retried for later messages and edits.
    """
    async with SessionLocal() as session:
        try:
            await set_request_context(session, user_id=author_id, workspace_id=workspace_id)
            message = await session.scalar(
                select(Message).where(
                    Message.id == message_id,
                    Message.workspace_id == workspace_id,
                    Message.channel_id == channel_id,
                )
            )
            existing = await session.scalars(
                select(MemoryItem).where(
                    MemoryItem.source_type == "message",
                    MemoryItem.source_id == message_id,
                )
            )
            for item in existing:
                await session.delete(item)
            if message is None or message.deleted_at is not None or not message.body.strip():
                await session.commit()
                return
            chunks = chunk_text(message.body)
            try:
                await index_memory(
                    session,
                    chunks,
                    workspace_id=workspace_id,
                    scope_type="channel",
                    scope_id=channel_id,
                    source_type="message",
                    source_id=message_id,
                    author_id=author_id,
                )
                await session.commit()
            except (NoProviderKeyError, ProviderError):
                await session.rollback()
                logger.info(
                    "message memory indexing skipped: no usable embedding provider "
                    "for workspace=%s",
                    workspace_id,
                )
        except Exception:
            await session.rollback()
            logger.exception("message memory indexing failed message_id=%s", message_id)


async def process_channel_message(
    workspace_id: UUID, channel_id: UUID, message_id: UUID, author_id: UUID
) -> None:
    """Remember a new or edited message, then check it against earlier decisions."""
    await index_channel_message(workspace_id, channel_id, message_id, author_id)
    try:
        await check_message(workspace_id, channel_id, message_id, author_id)
    except Exception:
        logger.exception("decision check failed message_id=%s", message_id)


async def _run(
    workspace_id: UUID,
    channel_id: UUID,
    message_id: UUID,
    author_id: UUID,
) -> None:
    try:
        await process_channel_message(workspace_id, channel_id, message_id, author_id)
    finally:
        await engine.dispose()


def index_message_job_sync(
    workspace_id: str,
    channel_id: str,
    message_id: str,
    author_id: str,
) -> None:
    asyncio.run(
        _run(
            UUID(workspace_id),
            UUID(channel_id),
            UUID(message_id),
            UUID(author_id),
        )
    )
