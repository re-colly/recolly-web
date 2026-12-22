from __future__ import annotations

import json
import logging
import uuid

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import set_request_context
from app.models.provider_key import ProviderKey
from app.models.user import User
from app.services.key_vault import decrypt_key, encrypt_key, mask_key


@pytest.fixture
def valid_key(monkeypatch):
    async def fake(provider: str, plaintext: str) -> bool:
        return True

    monkeypatch.setattr("app.api.routes.keys.validate_key", fake)


async def _outsider(session):
    user = User(email=f"key-outsider-{uuid.uuid4().hex[:8]}@example.com", password_hash="x")
    session.add(user)
    await session.commit()
    return user


def test_encrypt_roundtrip():
    encrypted = encrypt_key("AIza" + "x" * 35)
    assert encrypted.ciphertext
    assert decrypt_key(encrypted.ciphertext, encrypted.key_version) == "AIza" + "x" * 35
    assert mask_key("AIza" + "x" * 35) == "••••xxxx"


def test_missing_kek_fails_closed_in_production(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "kek_master_key", "")
    with pytest.raises(RuntimeError, match="KEK_MASTER_KEY"):
        encrypt_key("AIza" + "x" * 35)


async def test_key_is_masked_and_never_returned(
    client, session, seeded_workspace, auth_headers, valid_key
):
    plaintext = "AIza" + "x" * 35
    response = await client.post(
        "/me/keys",
        json={"provider": "gemini", "key": plaintext, "tier": "free"},
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["masked"] == "••••xxxx"
    assert plaintext not in json.dumps(payload)

    listed = await client.get("/me/keys", headers=auth_headers(seeded_workspace.member_id))
    assert plaintext not in json.dumps(listed.json())

    await set_request_context(session, user_id=seeded_workspace.member_id)
    row = await session.scalar(select(ProviderKey))
    assert row is not None
    assert plaintext.encode() not in row.ciphertext


async def test_validation_failure_stores_nothing(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    async def fake(provider: str, plaintext: str) -> bool:
        return False

    monkeypatch.setattr("app.api.routes.keys.validate_key", fake)
    response = await client.post(
        "/me/keys",
        json={"provider": "groq", "key": "gsk_" + "y" * 30, "tier": "free"},
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert response.status_code == 422
    await set_request_context(session, user_id=seeded_workspace.member_id)
    assert await session.scalar(select(ProviderKey)) is None


@pytest.mark.permissions
async def test_wrong_owner_cannot_delete_key(
    client, session, seeded_workspace, auth_headers, valid_key
):
    created = await client.post(
        "/me/keys",
        json={"provider": "gemini", "key": "AIza" + "z" * 35, "tier": "free"},
        headers=auth_headers(seeded_workspace.member_id),
    )
    outsider = await _outsider(session)
    response = await client.delete(
        f"/me/keys/{created.json()['id']}", headers=auth_headers(outsider.id)
    )
    assert response.status_code == 404


async def test_delete_key(client, seeded_workspace, auth_headers, valid_key):
    created = await client.post(
        "/me/keys",
        json={"provider": "gemini", "key": "AIza" + "q" * 35, "tier": "paid"},
        headers=auth_headers(seeded_workspace.member_id),
    )
    deleted = await client.delete(
        f"/me/keys/{created.json()['id']}",
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert deleted.status_code == 204
    listed = await client.get("/me/keys", headers=auth_headers(seeded_workspace.member_id))
    assert listed.json() == []


async def test_plaintext_key_is_not_logged(
    client, seeded_workspace, auth_headers, valid_key, caplog
):
    plaintext = "AIza" + "log" + "k" * 32
    with caplog.at_level(logging.DEBUG):
        response = await client.post(
            "/me/keys",
            json={"provider": "gemini", "key": plaintext, "tier": "free"},
            headers=auth_headers(seeded_workspace.member_id),
        )
    assert response.status_code == 201
    assert plaintext not in caplog.text
