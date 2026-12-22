"""Records what the agent looked at, and shows it to people who may see it."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import set_request_context
from app.models.message import Message, PrivateMessage
from app.schemas.explain import ExplanationOut, ExplanationSource
from app.services.channels import assert_channel_access, visible_channel_ids
from app.services.memory import MemoryHit
from app.services.messages import MessageError, find_message_channel
from app.services.private_chat import PrivateChatError, get_conversation


def build_trace(
    hits: list[MemoryHit], *, used: set[str], recent_count: int, provider: str
) -> dict[str, Any]:
    settings = get_settings()
    models = {"gemini": settings.gemini_chat_model, "groq": settings.groq_chat_model}
    return {
        "recent_messages": recent_count,
        "provider": provider,
        "model": models.get(provider),
        "sources": [
            {
                "id": f"S{index}",
                "used": f"S{index}" in used,
                "source_type": hit.source_type,
                "source_id": str(hit.source_id),
                "label": (hit.repo_ref or {}).get("path") or hit.source_type,
                "snippet": hit.content[:300],
                "scope_type": hit.scope_type,
                "scope_id": str(hit.scope_id),
                "repo_ref": hit.repo_ref,
            }
            for index, hit in enumerate(hits, start=1)
        ],
    }


async def _explanation(
    session: AsyncSession, message: Message | PrivateMessage, *, user_id: UUID, audience: str
) -> ExplanationOut:
    if message.trace is None:
        return ExplanationOut(recorded=False, audience=audience)
    channels = {
        str(value) for value in await visible_channel_ids(session, message.workspace_id, user_id)
    }
    sources = [ExplanationSource.model_validate(item) for item in message.trace["sources"]]
    # Channels can become restricted after the answer was written.
    shown = [item for item in sources if item.scope_type != "channel" or item.scope_id in channels]
    return ExplanationOut(
        recorded=True,
        audience=audience,
        recent_messages=message.trace["recent_messages"],
        sources=shown,
        hidden_sources=len(sources) - len(shown),
        provider=message.trace["provider"],
        model=message.trace["model"],
    )


async def explain_message(
    session: AsyncSession, *, message_id: UUID, user_id: UUID
) -> ExplanationOut:
    channel_id = await find_message_channel(session, message_id, user_id)
    channel = await assert_channel_access(session, channel_id, user_id)
    message = await session.scalar(
        select(Message).where(
            Message.id == message_id,
            Message.author_type == "agent",
            Message.deleted_at.is_(None),
        )
    )
    if message is None:
        raise MessageError(404, "answer not found")
    return await _explanation(
        session, message, user_id=user_id, audience=f"{channel.visibility}_channel"
    )


async def explain_private_message(
    session: AsyncSession, *, message_id: UUID, user_id: UUID
) -> ExplanationOut:
    await set_request_context(session, user_id=user_id)
    message = await session.scalar(
        select(PrivateMessage).where(
            PrivateMessage.id == message_id,
            PrivateMessage.user_id == user_id,
            PrivateMessage.role == "assistant",
        )
    )
    if message is None:
        raise PrivateChatError(404, "answer not found")
    await get_conversation(session, conversation_id=message.conversation_id, user_id=user_id)
    return await _explanation(session, message, user_id=user_id, audience="private_chat")
