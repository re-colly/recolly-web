from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import set_request_context
from app.models.provider_key import ProviderKey
from app.models.workspace import Workspace
from app.services.key_vault import decrypt_key
from app.services.providers.base import LLMProvider, NoProviderKeyError
from app.services.providers.gemini import GeminiProvider
from app.services.workspaces import workspace_settings


async def _embedding_key(session: AsyncSession, workspace_id: UUID, user_id: UUID) -> ProviderKey:
    await set_request_context(session, user_id=user_id, workspace_id=workspace_id)
    workspace = await session.get(Workspace, workspace_id)
    if workspace is None:
        raise NoProviderKeyError("Workspace is not available to select an embedding key")
    settings = workspace_settings(workspace)
    allowed = set(settings.get("allowed_providers") or [])
    if "gemini" not in allowed:
        raise NoProviderKeyError("Gemini is disabled for this workspace")
    conditions = [ProviderKey.provider == "gemini"]
    if not settings.get("allow_free_tier_keys", True):
        conditions.append(ProviderKey.tier == "paid")
    user_key = await session.scalar(
        select(ProviderKey)
        .where(
            ProviderKey.owner_type == "user",
            ProviderKey.owner_id == user_id,
            *conditions,
        )
        .order_by(ProviderKey.created_at)
    )
    if user_key is not None:
        return user_key
    workspace_key = await session.scalar(
        select(ProviderKey)
        .where(
            ProviderKey.owner_type == "workspace",
            ProviderKey.workspace_id == workspace_id,
            *conditions,
        )
        .order_by(ProviderKey.created_at)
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
