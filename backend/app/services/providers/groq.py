from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from app.core.config import get_settings
from app.services.providers.base import (
    ChatMessage,
    ProviderCapabilities,
    ProviderError,
    TextDelta,
)
from app.services.providers.gemini import _classify_status


class GroqProvider:
    name = "groq"

    def __init__(self, api_key: str, *, model: str | None = None) -> None:
        settings = get_settings()
        self.api_key = api_key
        self.base_url = settings.groq_base_url.rstrip("/")
        self.model = model or settings.groq_chat_model

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(streaming=True, embeddings=False)

    def classify_error(self, exc: Exception) -> str:
        if isinstance(exc, ProviderError):
            return exc.kind
        if isinstance(exc, httpx.TimeoutException):
            return "transient"
        return "fatal"

    async def generate(
        self, messages: list[ChatMessage], *, stream: bool = True
    ) -> AsyncIterator[TextDelta]:
        body = {
            "model": self.model,
            "stream": True,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=body,
            ) as response:
                if response.status_code != 200:
                    await response.aread()
                    raise ProviderError(
                        _classify_status(response.status_code),  # type: ignore[arg-type]
                        f"groq returned {response.status_code}",
                    )
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if not raw or raw == "[DONE]":
                        continue
                    try:
                        payload = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    for choice in payload.get("choices", []):
                        text = choice.get("delta", {}).get("content")
                        if text:
                            yield TextDelta(text=text, provider=self.name)

    async def transcribe(self, audio: bytes) -> str:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                f"{self.base_url}/audio/transcriptions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                files={"file": ("voice.wav", audio, "audio/wav")},
                data={"model": get_settings().groq_transcribe_model, "response_format": "json"},
            )
        if response.status_code != 200:
            raise ProviderError(
                _classify_status(response.status_code),  # type: ignore[arg-type]
                f"groq returned {response.status_code}",
            )
        return str(response.json().get("text", "")).strip()

    async def embed(self, texts: list[str]) -> list[list[float]]:
        raise ProviderError("fatal", "Groq does not provide embeddings")
