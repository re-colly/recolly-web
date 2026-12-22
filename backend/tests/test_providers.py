from __future__ import annotations

import json

import httpx
import pytest

from app.models.provider_key import ProviderKey
from app.services.key_vault import encrypt_key
from app.services.providers.base import (
    ChatMessage,
    NoProviderKeyError,
    ProviderError,
)
from app.services.providers.gemini import GeminiProvider
from app.services.providers.registry import generate_with_fallback


def _key(provider: str, plaintext: str = "test-key") -> ProviderKey:
    encrypted = encrypt_key(plaintext)
    return ProviderKey(
        provider=provider,
        ciphertext=encrypted.ciphertext,
        key_version=encrypted.key_version,
        owner_type="user",
        owner_id=__import__("uuid").uuid4(),
        last4=plaintext[-4:],
        tier="free",
    )


async def test_gemini_streaming(respx_mock):
    body = "\n".join(
        [
            'data: {"candidates":[{"content":{"parts":[{"text":"hel"}]}}]}',
            "",
            'data: {"candidates":[{"content":{"parts":[{"text":"lo"}]}}]}',
            "",
        ]
    )
    respx_mock.post(url__regex=r".*streamGenerateContent.*").mock(
        return_value=httpx.Response(200, text=body)
    )
    chunks = [
        chunk.text
        async for chunk in generate_with_fallback(
            [ChatMessage(role="user", content="hi")], [_key("gemini")]
        )
    ]
    assert "".join(chunks) == "hello"


async def test_429_retries_then_falls_back(respx_mock):
    gemini = respx_mock.post(url__regex=r".*streamGenerateContent.*").mock(
        return_value=httpx.Response(429)
    )
    groq = respx_mock.post(url__regex=r".*chat/completions.*").mock(
        return_value=httpx.Response(200, text='data: {"choices":[{"delta":{"content":"ok"}}]}\n\n')
    )
    chunks = [
        chunk.text
        async for chunk in generate_with_fallback(
            [ChatMessage(role="user", content="q")],
            [_key("gemini"), _key("groq")],
        )
    ]
    assert "".join(chunks) == "ok"
    assert gemini.call_count == 3
    assert groq.call_count == 1


async def test_auth_failure_does_not_retry(respx_mock):
    route = respx_mock.post(url__regex=r".*streamGenerateContent.*").mock(
        return_value=httpx.Response(401)
    )
    with pytest.raises(ProviderError):
        async for _ in generate_with_fallback(
            [ChatMessage(role="user", content="q")], [_key("gemini")]
        ):
            pass
    assert route.call_count == 1


async def test_no_key_is_actionable():
    with pytest.raises(NoProviderKeyError, match="Add a Gemini or Groq key"):
        async for _ in generate_with_fallback([ChatMessage(role="user", content="q")], []):
            pass


async def test_gemini_embeddings(respx_mock):
    vector = [0.01] * 768
    respx_mock.post(url__regex=r".*embedContent.*").mock(
        return_value=httpx.Response(200, json={"embedding": {"values": vector}})
    )
    provider = GeminiProvider("test-key")
    vectors = await provider.embed(["hello"])
    assert vectors == [vector]


async def test_gemini_request_includes_system_and_history(respx_mock):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(
            200, text='data: {"candidates":[{"content":{"parts":[{"text":"ok"}]}}]}\n\n'
        )

    respx_mock.post(url__regex=r".*streamGenerateContent.*").mock(side_effect=handler)
    provider = GeminiProvider("test-key")
    _ = [
        chunk
        async for chunk in provider.generate(
            [
                ChatMessage(role="system", content="rules"),
                ChatMessage(role="user", content="question"),
                ChatMessage(role="assistant", content="previous"),
            ]
        )
    ]
    assert captured["systemInstruction"]["parts"][0]["text"] == "rules"
    assert captured["contents"][1]["role"] == "model"
