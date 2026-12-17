from __future__ import annotations

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import set_request_context
from app.models.memory import MemoryItem
from app.models.message import Message
from app.services.memory import search_memory
from app.workers.messages import index_channel_message

DIM = get_settings().embedding_dim
VECTOR = [0.1] * DIM


async def test_channel_message_is_indexed_and_searchable(session, seeded_workspace, monkeypatch):
    async def fake_embed(session, *, workspace_id, user_id, texts, provider=None):
        return [[0.1] * DIM for _ in texts]

    monkeypatch.setattr("app.services.memory.embed_texts", fake_embed)
    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    message = Message(
        workspace_id=seeded_workspace.id,
        channel_id=seeded_workspace.channel_id,
        author_id=seeded_workspace.member_id,
        author_type="user",
        client_id="index-me",
        body="we chose redis for pubsub and caching",
        citations=[],
        status="complete",
    )
    session.add(message)
    await session.commit()

    await index_channel_message(
        seeded_workspace.id,
        seeded_workspace.channel_id,
        message.id,
        seeded_workspace.member_id,
    )

    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    item = await session.scalar(select(MemoryItem).where(MemoryItem.source_id == message.id))
    assert item is not None
    assert item.source_type == "message"
    assert item.scope_type == "channel"
    assert item.scope_id == seeded_workspace.channel_id
    assert "redis" in item.content

    hits = await search_memory(
        session,
        workspace_id=seeded_workspace.id,
        user_id=seeded_workspace.member_id,
        query="redis pubsub",
        query_embedding=VECTOR,
    )
    assert any(hit.source_id == message.id for hit in hits)


async def test_channel_post_enqueues_indexing(client, seeded_workspace, auth_headers, monkeypatch):
    calls: list[dict] = []

    async def fake_enqueue(**kwargs):
        calls.append(kwargs)

    monkeypatch.setattr("app.api.routes.messages.enqueue_message_index", fake_enqueue)
    response = await client.post(
        f"/channels/{seeded_workspace.channel_id}/messages",
        json={"client_id": "enqueue-index", "body": "index this decision"},
        headers=auth_headers(seeded_workspace.member_id),
    )

    assert response.status_code == 201, response.text
    assert calls
    assert str(calls[0]["message_id"]) == response.json()["id"]
    assert calls[0]["workspace_id"] == seeded_workspace.id
    assert calls[0]["channel_id"] == seeded_workspace.channel_id


async def test_deleted_message_removes_indexed_memory(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    async def fake_embed(session, *, workspace_id, user_id, texts, provider=None):
        return [[0.1] * DIM for _ in texts]

    monkeypatch.setattr("app.services.memory.embed_texts", fake_embed)

    async def fake_enqueue(**kwargs):
        if kwargs.get("replace"):
            return
        await index_channel_message(
            kwargs["workspace_id"], kwargs["channel_id"], kwargs["message_id"], kwargs["author_id"]
        )

    monkeypatch.setattr("app.api.routes.messages.enqueue_message_index", fake_enqueue)
    headers = auth_headers(seeded_workspace.member_id)
    created = await client.post(
        f"/channels/{seeded_workspace.channel_id}/messages",
        json={"client_id": "delete-index", "body": "temporary decision"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    message_id = created.json()["id"]

    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    assert await session.scalar(select(MemoryItem)) is not None

    deleted = await client.delete(f"/messages/{message_id}", headers=headers)
    assert deleted.status_code == 204
    await session.rollback()
    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    assert await session.scalar(select(MemoryItem)) is None
