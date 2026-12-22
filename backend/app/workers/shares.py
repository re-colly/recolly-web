from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from sqlalchemy import select

from app.core.db import SessionLocal, engine, set_request_context
from app.models.message import PrivateMessage, Share
from app.services.chunking import MemoryChunk
from app.services.memory import index_memory
from app.services.providers.base import NoProviderKeyError, ProviderError
from app.services.redaction import redact_secrets

logger = logging.getLogger(__name__)


async def index_share(share_id: UUID, shared_by: UUID) -> None:
    """Embed and index a committed share in the worker process."""
    async with SessionLocal() as session:
        try:
            await set_request_context(session, user_id=shared_by)
            share = await session.scalar(
                select(Share)
                .where(Share.id == share_id, Share.shared_by == shared_by)
                .with_for_update()
            )
            if share is None:
                return
            await set_request_context(session, user_id=shared_by, workspace_id=share.workspace_id)
            message_ids = [UUID(value) for value in share.source_message_ids or []]
            rows = await session.execute(
                select(PrivateMessage)
                .where(
                    PrivateMessage.conversation_id == share.source_conversation_id,
                    PrivateMessage.id.in_(message_ids),
                )
                .order_by(PrivateMessage.created_at, PrivateMessage.id)
            )
            messages = list(rows.scalars().all())
            if not messages:
                return
            chunks = [
                MemoryChunk(content=redact_secrets(message.body).text) for message in messages
            ]
            try:
                await index_memory(
                    session,
                    chunks,
                    workspace_id=share.workspace_id,
                    scope_type=share.target_scope_type,
                    scope_id=share.target_scope_id,
                    source_type="share",
                    source_id=share.id,
                    author_id=shared_by,
                )
                await session.commit()
            except (NoProviderKeyError, ProviderError):
                await session.rollback()
                logger.info(
                    "share memory indexing skipped: no usable embedding provider for share=%s",
                    share_id,
                )
        except Exception:
            await session.rollback()
            logger.exception("share memory indexing failed share_id=%s", share_id)


async def _run(share_id: UUID, shared_by: UUID) -> None:
    try:
        await index_share(share_id, shared_by)
    finally:
        await engine.dispose()


def index_share_job_sync(share_id: str, shared_by: str) -> None:
    asyncio.run(_run(UUID(share_id), UUID(shared_by)))
