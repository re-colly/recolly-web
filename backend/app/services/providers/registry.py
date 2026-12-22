from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import AsyncIterator

import httpx
from cryptography.exceptions import InvalidTag

from app.core.metrics import increment
from app.models.provider_key import ProviderKey
from app.services.key_vault import decrypt_key
from app.services.providers.base import (
    ChatMessage,
    LLMProvider,
    NoProviderKeyError,
    ProviderError,
    TextDelta,
)
from app.services.providers.gemini import GeminiProvider
from app.services.providers.groq import GroqProvider
from app.services.rate_limit import allow_request

logger = logging.getLogger(__name__)


class ProviderRegistry:
    @staticmethod
    def for_key(provider_key: ProviderKey) -> LLMProvider:
        plaintext = decrypt_key(provider_key.ciphertext, provider_key.key_version)
        if provider_key.provider == "gemini":
            return GeminiProvider(plaintext)
        if provider_key.provider == "groq":
            return GroqProvider(plaintext)
        raise ProviderError("fatal", f"unsupported provider: {provider_key.provider}")


async def generate_with_fallback(
    messages: list[ChatMessage],
    keys: list[ProviderKey],
    *,
    stream: bool = True,
) -> AsyncIterator[TextDelta]:
    if not keys:
        raise NoProviderKeyError("Add a Gemini or Groq key in Settings")

    last_error: Exception | None = None
    for key in keys:
        key_id = getattr(key, "id", None)
        if key_id is not None and not await allow_request(key_id):
            last_error = ProviderError(
                "rate_limited", f"{key.provider} rate limit reached; try again shortly"
            )
            increment("provider_errors_total", kind="rate_limited", provider=key.provider)
            continue
        try:
            provider = ProviderRegistry.for_key(key)
        except (InvalidTag, RuntimeError, ValueError):
            logger.error("a saved AI key can't be opened; is KEK_MASTER_KEY the same everywhere?")
            last_error = ProviderError("key_unreadable", "the saved key can't be opened")
            increment("provider_errors_total", kind="key_unreadable", provider=key.provider)
            continue
        for attempt in range(3):
            started = False
            try:
                async for delta in provider.generate(messages, stream=stream):
                    started = True
                    delta.key_owner = getattr(key, "owner_type", "")
                    yield delta
                return
            except ProviderError as exc:
                last_error = exc
                increment("provider_errors_total", kind=exc.kind, provider=key.provider)
                if started:
                    raise
                if exc.kind in {"rate_limited", "transient"} and attempt < 2:
                    await asyncio.sleep((0.1 * (2**attempt)) + random.uniform(0, 0.05))
                    continue
                break
            except httpx.HTTPError as exc:
                last_error = ProviderError("transient", "provider transport error")
                increment("provider_errors_total", kind="transient", provider=key.provider)
                if started:
                    raise last_error from exc
                if attempt < 2:
                    await asyncio.sleep((0.1 * (2**attempt)) + random.uniform(0, 0.05))
                    continue
                break
            except Exception as exc:  # pragma: no cover - defensive
                last_error = exc
                increment("provider_errors_total", kind="fatal", provider=key.provider)
                if started:
                    raise
                break
    if isinstance(last_error, ProviderError):
        raise last_error
    raise ProviderError("fatal", str(last_error) if last_error else "provider failed")
