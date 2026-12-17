from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import set_request_context
from app.models.provider_key import ProviderKey
from app.services.key_vault import decrypt_key
from app.services.providers.base import LLMProvider, NoProviderKeyError
from app.services.providers.gemini import GeminiProvider


async def _embedding_key(session: AsyncSession, workspace_id: UUID, user_id: UUID) -> ProviderKey:
    await set_request_context(session, user_id=user_id)
    user_key = await session.scalar(
        select(ProviderKey).where(
            ProviderKey.owner_type == "user",
            ProviderKey.owner_id == user_id,
            ProviderKey.provider == "gemini",
        )
    )
    if user_key is not None:
        return user_key
    await set_request_context(session, user_id=user_id, workspace_id=workspace_id)
    workspace_key = await session.scalar(
        select(ProviderKey).where(
            ProviderKey.owner_type == "workspace",
            ProviderKey.workspace_id == workspace_id,
            ProviderKey.provider == "gemini",
        )
    )
    if workspace_key is None:
        raise NoProviderKeyError("Add a Gemini key to embed memory for this workspace")
    return workspace_key


async def embed_texts(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    user_id: UUID,
    texts: list[str],
    provider: LLMProvider | None = None,
) -> list[list[float]]:
    if not texts:
        return []
    if provider is None:
        key = await _embedding_key(session, workspace_id, user_id)
        plaintext = decrypt_key(key.ciphertext, key.key_version)
        provider = GeminiProvider(plaintext)
    vectors = await provider.embed(texts)
    expected = get_settings().embedding_dim
    for vector in vectors:
        if len(vector) != expected:
            raise ValueError(f"embedding dimension {len(vector)} does not match pinned {expected}")
    return vectors
