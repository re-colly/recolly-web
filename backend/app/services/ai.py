from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.provider_key import ProviderKey
from app.models.usage import UsageRecord
from app.services.providers.base import ChatMessage
from app.services.providers.registry import generate_with_fallback


@dataclass
class Generated:
    text: str
    provider: str
    key_owner: str


async def generate_text(
    session: AsyncSession,
    prompt: list[ChatMessage],
    keys: list[ProviderKey],
    *,
    workspace_id: UUID,
    user_id: UUID,
    request_type: str,
) -> Generated:
    """Run a prompt to the end and record its usage. The caller commits."""
    text = ""
    provider = keys[0].provider if keys else ""
    key_owner = ""
    async for delta in generate_with_fallback(prompt, keys, stream=True):
        text += delta.text
        provider = delta.provider
        key_owner = delta.key_owner
    session.add(
        UsageRecord(
            workspace_id=workspace_id,
            user_id=user_id,
            provider=provider,
            request_type=request_type,
            input_tokens=sum(len(message.content) for message in prompt) // 4,
            output_tokens=len(text) // 4,
        )
    )
    return Generated(text=text, provider=provider, key_owner=key_owner)
