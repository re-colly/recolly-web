from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal, Protocol

Role = Literal["system", "user", "assistant"]
ProviderErrorKind = Literal[
    "rate_limited",
    "auth_failed",
    "quota_exhausted",
    "transient",
    "too_large",  # the question and its sources don't fit the key's limits
    "model_unavailable",  # the server is set to a model that the provider doesn't offer
    "key_unreadable",  # the saved key was locked with another KEK_MASTER_KEY
    "fatal",
]


@dataclass
class ChatMessage:
    role: Role
    content: str


@dataclass
class TextDelta:
    text: str
    provider: str
    key_owner: str = ""


@dataclass
class ProviderCapabilities:
    streaming: bool
    embeddings: bool


class ProviderError(Exception):
    def __init__(self, kind: ProviderErrorKind, message: str) -> None:
        super().__init__(message)
        self.kind = kind


class NoProviderKeyError(Exception):
    pass


class LLMProvider(Protocol):
    name: str

    def generate(
        self, messages: list[ChatMessage], *, stream: bool = True
    ) -> AsyncIterator[TextDelta]: ...

    async def embed(self, texts: list[str]) -> list[list[float]]: ...

    async def transcribe(self, audio: bytes) -> str:
        """Turn a WAV recording into text."""
        ...

    def capabilities(self) -> ProviderCapabilities: ...

    def classify_error(self, exc: Exception) -> ProviderErrorKind: ...
