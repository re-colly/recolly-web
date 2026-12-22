from __future__ import annotations

import base64
import hashlib
import os
from dataclasses import dataclass

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


@dataclass
class EncryptedKey:
    ciphertext: bytes
    key_version: int


def _master_key() -> bytes:
    settings = get_settings()
    if settings.kek_master_key:
        raw = base64.b64decode(settings.kek_master_key)
        if len(raw) != 32:
            raise ValueError("KEK_MASTER_KEY must decode to 32 bytes")
        return raw
    if settings.environment not in {"dev", "test"}:
        raise RuntimeError("KEK_MASTER_KEY is required outside development/test")
    # Development fallback only. Production must set KEK_MASTER_KEY or KMS.
    return hashlib.sha256(settings.jwt_secret.encode()).digest()


def encrypt_key(plaintext: str) -> EncryptedKey:
    nonce = os.urandom(12)
    ciphertext = AESGCM(_master_key()).encrypt(nonce, plaintext.encode(), None)
    return EncryptedKey(ciphertext=nonce + ciphertext, key_version=1)


def decrypt_key(ciphertext: bytes, key_version: int) -> str:
    if key_version != 1:
        raise ValueError("unsupported key version")
    nonce, payload = ciphertext[:12], ciphertext[12:]
    return AESGCM(_master_key()).decrypt(nonce, payload, None).decode()


def mask_key(plaintext: str) -> str:
    return "••••" + plaintext[-4:]


async def validate_key(provider: str, plaintext: str) -> bool:
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            if provider == "gemini":
                response = await client.get(
                    f"{settings.gemini_base_url}/models",
                    headers={"x-goog-api-key": plaintext},
                )
            elif provider == "groq":
                response = await client.get(
                    f"{settings.groq_base_url}/models",
                    headers={"Authorization": f"Bearer {plaintext}"},
                )
            else:
                return False
        return response.status_code == 200
    except httpx.HTTPError:
        return False
