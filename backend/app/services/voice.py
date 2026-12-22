from __future__ import annotations

from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.usage import UsageRecord
from app.services.agent import _load_keys
from app.services.providers.base import NoProviderKeyError, ProviderError
from app.services.providers.registry import ProviderRegistry
from app.services.rate_limit import allow_request


async def transcribe(
    session: AsyncSession, *, workspace_id: UUID, user_id: UUID, audio: bytes
) -> str:
    """Write out a recording with the first key that works. The audio is not saved."""
    keys = await _load_keys(session, workspace_id, user_id)
    if not keys:
        raise NoProviderKeyError("Add a Gemini or Groq key to use voice notes")
    error = ProviderError("rate_limited", "rate limit reached; try again shortly")
    for key in keys:
        if not await allow_request(key.id):
            continue
        try:
            text = await ProviderRegistry.for_key(key).transcribe(audio)
        except ProviderError as exc:
            error = exc
            continue
        except httpx.HTTPError:
            error = ProviderError("transient", "the AI provider could not be reached")
            continue
        session.add(
            UsageRecord(
                workspace_id=workspace_id,
                user_id=user_id,
                provider=key.provider,
                request_type="transcription",
                input_tokens=0,
                output_tokens=len(text) // 4,
            )
        )
        return text
    raise error
