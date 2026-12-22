from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import set_request_context
from app.models.membership import Membership
from app.models.memory import MemoryItem
from app.models.message import Message, PrivateConversation, PrivateMessage
from app.models.user import User

DIM = get_settings().embedding_dim
VECTOR = [0.1] * DIM

pytestmark = pytest.mark.permissions


@pytest.fixture(autouse=True)
def no_agent(monkeypatch):
    async def noop(**kwargs):
        return None

    monkeypatch.setattr("app.api.routes.private_chat.enqueue_agent_job", noop)


@pytest.fixture(autouse=True)
def fake_embeddings(monkeypatch):
    async def fake_embed(session, *, workspace_id, user_id, texts, provider=None):
        return [[0.1] * DIM for _ in texts]

    monkeypatch.setattr("app.services.memory.embed_texts", fake_embed)


async def _conversation(client, workspace_id, headers, title="secret chat"):
    response = await client.post(
        f"/workspaces/{workspace_id}/private-conversations",
        json={"title": title},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _send(client, conversation_id, headers, body):
    response = await client.post(
        f"/private-conversations/{conversation_id}/messages",
        json={"body": body},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_private_message_stays_out_of_memory(client, session, seeded_workspace, auth_headers):
    headers = auth_headers(seeded_workspace.member_id)
    conversation = await _conversation(client, seeded_workspace.id, headers)
    message = await _send(client, conversation["id"], headers, "private alpha detail")
    assert message["role"] == "user"

    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    assert await session.scalar(select(MemoryItem)) is None


async def test_private_conversation_is_owner_only(client, session, seeded_workspace, auth_headers):
    headers = auth_headers(seeded_workspace.member_id)
    conversation = await _conversation(client, seeded_workspace.id, headers)
    await _send(client, conversation["id"], headers, "mine")

    outsider = User(email=f"pc-outsider-{uuid.uuid4().hex[:8]}@example.com", password_hash="x")
    session.add(outsider)
    await session.commit()
    outsider_headers = auth_headers(outsider.id)
    listed = await client.get(
        f"/private-conversations/{conversation['id']}/messages",
        headers=outsider_headers,
    )
    assert listed.status_code == 404
    sent = await client.post(
        f"/private-conversations/{conversation['id']}/messages",
        json={"body": "not mine"},
        headers=outsider_headers,
    )
    assert sent.status_code == 404


async def test_removed_member_loses_private_chat_access(
    client, session, seeded_workspace, auth_headers
):
    headers = auth_headers(seeded_workspace.member_id)
    conversation = await _conversation(client, seeded_workspace.id, headers)
    await _send(client, conversation["id"], headers, "private note")

    await set_request_context(
        session, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
    )
    membership = await session.scalar(
        select(Membership).where(
            Membership.workspace_id == seeded_workspace.id,
            Membership.user_id == seeded_workspace.member_id,
        )
    )
    assert membership is not None
    await session.delete(membership)
    await session.commit()

    listed = await client.get(
        f"/private-conversations/{conversation['id']}/messages", headers=headers
    )
    assert listed.status_code == 404
    sent = await client.post(
        f"/private-conversations/{conversation['id']}/messages",
        json={"body": "removed member"},
        headers=headers,
    )
    assert sent.status_code == 404


async def test_share_copies_redacts_indexes_and_unshare_removes(
    client, session, seeded_workspace, auth_headers
):
    headers = auth_headers(seeded_workspace.member_id)
    conversation = await _conversation(client, seeded_workspace.id, headers)
    first = await _send(
        client,
        conversation["id"],
        headers,
        "we chose redis for pubsub",
    )
    secret = "ghp_" + "a" * 36
    second = await _send(
        client,
        conversation["id"],
        headers,
        f"keep this safe {secret}",
    )

    shared = await client.post(
        f"/private-conversations/{conversation['id']}/share",
        json={
            "message_ids": [first["id"], second["id"]],
            "target_scope_type": "channel",
            "target_scope_id": str(seeded_workspace.channel_id),
        },
        headers=headers,
    )
    assert shared.status_code == 201, shared.text
    payload = shared.json()
    assert len(payload["copied_message_ids"]) == 2
    share_id = payload["id"]

    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    rows = (
        (
            await session.execute(
                select(Message).where(Message.id.in_(payload["copied_message_ids"]))
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 2
    assert all("ghp_" not in row.body for row in rows)
    assert any("redis" in row.body for row in rows)

    memory = (
        (await session.execute(select(MemoryItem).where(MemoryItem.source_type == "share")))
        .scalars()
        .all()
    )
    assert len(memory) >= 2
    assert all(item.scope_type == "channel" for item in memory)
    assert all(str(item.source_id) == share_id for item in memory)

    removed = await client.delete(f"/shares/{share_id}", headers=headers)
    assert removed.status_code == 204
    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    assert (
        await session.scalar(select(Message).where(Message.id.in_(payload["copied_message_ids"])))
    ) is None
    assert (
        await session.scalar(select(MemoryItem).where(MemoryItem.source_type == "share"))
    ) is None


async def test_deleting_conversation_removes_share_copies_and_memory(
    client, session, seeded_workspace, auth_headers
):
    headers = auth_headers(seeded_workspace.member_id)
    conversation = await _conversation(client, seeded_workspace.id, headers)
    message = await _send(client, conversation["id"], headers, "delete with conversation")
    shared = await client.post(
        f"/private-conversations/{conversation['id']}/share",
        json={
            "message_ids": [message["id"]],
            "target_scope_type": "channel",
            "target_scope_id": str(seeded_workspace.channel_id),
        },
        headers=headers,
    )
    assert shared.status_code == 201, shared.text
    copied_ids = shared.json()["copied_message_ids"]

    deleted = await client.delete(f"/private-conversations/{conversation['id']}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    assert (
        await client.get(f"/private-conversations/{conversation['id']}/messages", headers=headers)
    ).status_code == 404

    await session.rollback()
    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    assert (await session.scalar(select(Message).where(Message.id.in_(copied_ids)))) is None
    assert await session.scalar(select(MemoryItem)) is None
    assert await session.scalar(select(PrivateConversation)) is None
    assert await session.scalar(select(PrivateMessage)) is None


async def test_share_to_workspace_indexes_without_channel_copy(
    client, session, seeded_workspace, auth_headers
):
    headers = auth_headers(seeded_workspace.member_id)
    conversation = await _conversation(client, seeded_workspace.id, headers)
    message = await _send(client, conversation["id"], headers, "workspace wide fact")
    shared = await client.post(
        f"/private-conversations/{conversation['id']}/share",
        json={
            "message_ids": [message["id"]],
            "target_scope_type": "workspace",
            "target_scope_id": str(seeded_workspace.id),
        },
        headers=headers,
    )
    assert shared.status_code == 201, shared.text
    assert shared.json()["copied_message_ids"] == []

    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    memory = await session.scalar(select(MemoryItem))
    assert memory is not None
    assert memory.scope_type == "workspace"
    assert memory.scope_id == seeded_workspace.id


async def test_share_to_restricted_channel_without_membership_is_404(
    client, seeded_workspace, auth_headers
):
    owner_headers = auth_headers(seeded_workspace.owner_id)
    member_headers = auth_headers(seeded_workspace.member_id)
    conversation = await _conversation(client, seeded_workspace.id, member_headers)
    message = await _send(client, conversation["id"], member_headers, "secret")
    channel = await client.post(
        f"/workspaces/{seeded_workspace.id}/channels",
        json={"name": "private-room", "visibility": "restricted"},
        headers=owner_headers,
    )
    response = await client.post(
        f"/private-conversations/{conversation['id']}/share",
        json={
            "message_ids": [message["id"]],
            "target_scope_type": "channel",
            "target_scope_id": channel.json()["id"],
        },
        headers=member_headers,
    )
    assert response.status_code == 404


async def test_share_without_embedding_key_is_422_and_rolls_back(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    async def no_key(session, *, workspace_id, user_id, texts, provider=None):
        from app.services.providers.base import NoProviderKeyError

        raise NoProviderKeyError("Add a Gemini key")

    monkeypatch.setattr("app.services.memory.embed_texts", no_key)
    headers = auth_headers(seeded_workspace.member_id)
    conversation = await _conversation(client, seeded_workspace.id, headers)
    message = await _send(client, conversation["id"], headers, "needs embedding")
    response = await client.post(
        f"/private-conversations/{conversation['id']}/share",
        json={
            "message_ids": [message["id"]],
            "target_scope_type": "channel",
            "target_scope_id": str(seeded_workspace.channel_id),
        },
        headers=headers,
    )
    assert response.status_code == 422
    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    copied = (
        (
            await session.execute(
                select(Message).where(Message.author_id == seeded_workspace.member_id)
            )
        )
        .scalars()
        .all()
    )
    assert copied == []


async def test_async_share_indexing_worker_indexes_after_commit(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    from types import SimpleNamespace

    from app.workers.shares import index_share

    headers = auth_headers(seeded_workspace.member_id)
    conversation = await _conversation(client, seeded_workspace.id, headers)
    message = await _send(client, conversation["id"], headers, "async shared fact")
    queued: list[dict] = []

    async def capture_enqueue(**kwargs):
        queued.append(kwargs)

    monkeypatch.setattr("app.api.routes.private_chat.enqueue_share_index", capture_enqueue)
    monkeypatch.setattr(
        "app.api.routes.private_chat.get_settings",
        lambda: SimpleNamespace(run_jobs_inline=False),
    )
    shared = await client.post(
        f"/private-conversations/{conversation['id']}/share",
        json={
            "message_ids": [message["id"]],
            "target_scope_type": "channel",
            "target_scope_id": str(seeded_workspace.channel_id),
        },
        headers=headers,
    )
    assert shared.status_code == 201, shared.text
    assert queued and str(queued[0]["share_id"]) == shared.json()["id"]

    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    await session.rollback()
    assert await session.scalar(select(MemoryItem)) is None

    await index_share(queued[0]["share_id"], queued[0]["shared_by"])

    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    memory = await session.scalar(select(MemoryItem).where(MemoryItem.source_type == "share"))
    assert memory is not None
    assert memory.scope_type == "channel"
    assert memory.scope_id == seeded_workspace.channel_id
