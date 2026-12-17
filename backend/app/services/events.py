from __future__ import annotations

import json
import logging
from typing import Literal
from uuid import UUID

from app.core.redis import get_redis

logger = logging.getLogger(__name__)
ScopeType = Literal["channel", "private"]


def channel_key(workspace_id: UUID, channel_id: UUID) -> str:
    return f"ws:{workspace_id}:ch:{channel_id}"


def private_key(workspace_id: UUID, conversation_id: UUID) -> str:
    return f"ws:{workspace_id}:pc:{conversation_id}"


def scope_key(workspace_id: UUID, scope_type: ScopeType, scope_id: UUID) -> str:
    if scope_type == "channel":
        return channel_key(workspace_id, scope_id)
    return private_key(workspace_id, scope_id)


async def publish_event(
    workspace_id: UUID,
    scope_type: ScopeType,
    scope_id: UUID,
    event: dict,
) -> None:
    payload = json.dumps(event, default=str)
    try:
        await get_redis().publish(scope_key(workspace_id, scope_type, scope_id), payload)
    except Exception:
        logger.exception("failed to publish realtime event")
