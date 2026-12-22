from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from app.core.config import get_settings
from app.core.db import engine

logger = logging.getLogger(__name__)

INDEX_TIMEOUT_SECONDS = 60 * 60


async def enqueue_index(repository_id: UUID) -> None:
    if get_settings().run_jobs_inline:
        from app.services.github_indexer import index_repository

        asyncio.create_task(index_repository(repository_id))
        return

    from app.workers.queue import enqueue

    try:
        await enqueue(
            "app.workers.indexer.index_repository_sync",
            str(repository_id),
            timeout=INDEX_TIMEOUT_SECONDS,
        )
    except Exception:
        logger.exception("failed to enqueue repository indexing")


async def _run(repository_id: UUID) -> None:
    from app.services.github_indexer import index_repository

    try:
        await index_repository(repository_id)
    finally:
        await engine.dispose()


def index_repository_sync(repository_id: str) -> None:
    asyncio.run(_run(UUID(repository_id)))
