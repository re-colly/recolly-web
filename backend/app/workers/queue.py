from __future__ import annotations

import asyncio
import logging
from typing import Literal
from uuid import UUID

from app.core.config import get_settings

logger = logging.getLogger(__name__)


async def enqueue_agent_job(
    *,
    workspace_id: UUID,
    scope_type: Literal["channel", "private"],
    scope_id: UUID,
    message_id: UUID,
    asker_id: UUID,
) -> None:
    """Queue an agent reply. Inline mode is the default for local development."""
    if get_settings().run_jobs_inline:
        from app.services.agent import AgentJob, run_agent_job

        job = AgentJob(
            workspace_id=workspace_id,
            scope_type=scope_type,
            scope_id=scope_id,
            message_id=message_id,
            asker_id=asker_id,
        )
        asyncio.create_task(run_agent_job(job))
        return

    from app.workers.agent import run_agent_job_sync

    try:
        from rq import Queue

        from app.core.redis import get_redis

        Queue(connection=get_redis()).enqueue(
            run_agent_job_sync,
            str(workspace_id),
            scope_type,
            str(scope_id),
            str(message_id),
            str(asker_id),
        )
    except Exception:
        logger.exception("failed to enqueue agent job")


async def enqueue_message_index(
    *,
    workspace_id: UUID,
    channel_id: UUID,
    message_id: UUID,
    author_id: UUID,
) -> None:
    """Queue channel-message embedding/indexing."""
    if get_settings().run_jobs_inline:
        from app.workers.messages import index_channel_message

        async def _run_inline() -> None:
            try:
                await index_channel_message(workspace_id, channel_id, message_id, author_id)
            except Exception:
                logger.exception("inline message indexing failed")

        asyncio.create_task(_run_inline())
        return

    try:
        from rq import Queue

        from app.core.redis import get_redis

        Queue(connection=get_redis()).enqueue(
            "app.workers.messages.index_message_job_sync",
            str(workspace_id),
            str(channel_id),
            str(message_id),
            str(author_id),
        )
    except Exception:
        logger.exception("failed to enqueue message indexing")


async def enqueue_share_index(*, share_id: UUID, shared_by: UUID) -> None:
    """Queue embedding/indexing of a committed share."""
    if get_settings().run_jobs_inline:
        from app.workers.shares import index_share

        async def _run_inline() -> None:
            try:
                await index_share(share_id, shared_by)
            except Exception:
                logger.exception("inline share indexing failed")

        asyncio.create_task(_run_inline())
        return

    try:
        from rq import Queue

        from app.core.redis import get_redis

        Queue(connection=get_redis()).enqueue(
            "app.workers.shares.index_share_job_sync",
            str(share_id),
            str(shared_by),
        )
    except Exception:
        logger.exception("failed to enqueue share indexing")
