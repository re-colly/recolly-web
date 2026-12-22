from __future__ import annotations

import asyncio
from uuid import UUID

from app.core.db import engine
from app.services.agent import AgentJob, run_agent_job


async def _run(
    workspace_id: UUID,
    scope_type: str,
    scope_id: UUID,
    message_id: UUID,
    asker_id: UUID,
    reply_id: UUID | None = None,
) -> None:
    try:
        await run_agent_job(
            AgentJob(
                workspace_id=workspace_id,
                scope_type=scope_type,  # type: ignore[arg-type]
                scope_id=scope_id,
                message_id=message_id,
                asker_id=asker_id,
                reply_id=reply_id,
            )
        )
    finally:
        # RQ calls this function in a fresh event loop for every job. Dispose the
        # shared async engine so pooled connections are not bound to a closed loop.
        await engine.dispose()


def run_agent_job_sync(
    workspace_id: str,
    scope_type: str,
    scope_id: str,
    message_id: str,
    asker_id: str,
    reply_id: str | None = None,
) -> None:
    asyncio.run(
        _run(
            UUID(workspace_id),
            scope_type,
            UUID(scope_id),
            UUID(message_id),
            UUID(asker_id),
            UUID(reply_id) if reply_id else None,
        )
    )
