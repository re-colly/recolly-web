from __future__ import annotations

import asyncio
import logging
from typing import Literal
from uuid import UUID

from app.core.config import get_settings

logger = logging.getLogger(__name__)


async def enqueue(function, *args, timeout: int | None = None) -> None:
    """Add a job to RQ, which needs a synchronous Redis client.

    ``timeout`` is in seconds. Without it a job gets RQ's default of 3 minutes.
    """

    def run() -> None:
        from redis import Redis
        from rq import Queue

        with Redis.from_url(get_settings().redis_url) as connection:
            Queue(connection=connection).enqueue(function, *args, job_timeout=timeout)

    await asyncio.to_thread(run)


async def enqueue_agent_job(
    *,
    workspace_id: UUID,
    scope_type: Literal["channel", "private"],
    scope_id: UUID,
    message_id: UUID,
    asker_id: UUID,
    reply_id: UUID | None = None,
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
            reply_id=reply_id,
        )
        asyncio.create_task(run_agent_job(job))
        return

    from app.workers.agent import run_agent_job_sync

    try:
        await enqueue(
            run_agent_job_sync,
            str(workspace_id),
            scope_type,
            str(scope_id),
            str(message_id),
            str(asker_id),
            str(reply_id) if reply_id else None,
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
        from app.workers.messages import process_channel_message

        async def _run_inline() -> None:
            try:
                await process_channel_message(workspace_id, channel_id, message_id, author_id)
            except Exception:
                logger.exception("inline message indexing failed")

        asyncio.create_task(_run_inline())
        return

    try:
        await enqueue(
            "app.workers.messages.index_message_job_sync",
            str(workspace_id),
            str(channel_id),
            str(message_id),
            str(author_id),
        )
    except Exception:
        logger.exception("failed to enqueue message indexing")


async def enqueue_pr_review(
    *,
    repository_id: UUID,
    pr_number: int,
    asker_id: UUID,
    channel_id: UUID,
    message_id: UUID,
) -> None:
    """Queue a PR review when the API is not running jobs inline."""
    if get_settings().run_jobs_inline:
        from app.workers.pr_review import run_pr_review_job

        asyncio.create_task(
            run_pr_review_job(repository_id, pr_number, asker_id, channel_id, message_id)
        )
        return

    try:
        await enqueue(
            "app.workers.pr_review.run_pr_review_job_sync",
            str(repository_id),
            int(pr_number),
            str(asker_id),
            str(channel_id),
            str(message_id),
        )
    except Exception:
        logger.exception("failed to enqueue PR review job")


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
        await enqueue(
            "app.workers.shares.index_share_job_sync",
            str(share_id),
            str(shared_by),
        )
    except Exception:
        logger.exception("failed to enqueue share indexing")


async def enqueue_decision_proposal(
    *,
    workspace_id: UUID,
    channel_id: UUID,
    decision_id: UUID,
    asker_id: UUID,
) -> None:
    if get_settings().run_jobs_inline:
        from app.workers.decisions import generate_decision_proposal

        asyncio.create_task(
            generate_decision_proposal(workspace_id, channel_id, decision_id, asker_id)
        )
        return
    try:
        await enqueue(
            "app.workers.decisions.run_decision_proposal_job_sync",
            str(workspace_id),
            str(channel_id),
            str(decision_id),
            str(asker_id),
        )
    except Exception:
        logger.exception("failed to enqueue decision proposal")


async def enqueue_decision_index(
    *,
    workspace_id: UUID,
    channel_id: UUID,
    decision_id: UUID,
    actor_id: UUID,
) -> None:
    if get_settings().run_jobs_inline:
        from app.workers.decisions import index_confirmed_decision

        async def _run_inline() -> None:
            try:
                await index_confirmed_decision(workspace_id, channel_id, decision_id, actor_id)
            except Exception:
                logger.exception("inline decision indexing failed")

        asyncio.create_task(_run_inline())
        return
    try:
        await enqueue(
            "app.workers.decisions.index_decision_job_sync",
            str(workspace_id),
            str(channel_id),
            str(decision_id),
            str(actor_id),
        )
    except Exception:
        logger.exception("failed to enqueue decision indexing")
