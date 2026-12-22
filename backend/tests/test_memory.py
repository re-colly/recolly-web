from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import set_request_context
from app.models.memory import MemoryItem
from app.models.user import User
from app.services.chunking import MemoryChunk, chunk_text
from app.services.memory import index_memory, search_memory

pytestmark = pytest.mark.permissions

DIM = get_settings().embedding_dim
VECTOR = [0.1] * DIM
MODEL = get_settings().gemini_embedding_model


async def _add_memory(
    session,
    *,
    workspace_id,
    owner_id,
    scope_type,
    scope_id,
    content,
    embedding=VECTOR,
    embedding_model=MODEL,
):
    await set_request_context(session, user_id=owner_id, workspace_id=workspace_id)
    item = MemoryItem(
        workspace_id=workspace_id,
        source_type="message",
        source_id=uuid.uuid4(),
        scope_type=scope_type,
        scope_id=scope_id,
        author_id=owner_id,
        content=content,
        embedding=embedding,
        embedding_model=embedding_model,
    )
    session.add(item)
    await session.flush()
    return item


async def test_search_filters_private_and_restricted_scopes(
    session, client, seeded_two_workspaces, auth_headers
):
    first, second = seeded_two_workspaces
    created = await client.post(
        f"/workspaces/{first.id}/channels",
        json={"name": "secret-room", "visibility": "restricted"},
        headers=auth_headers(first.owner_id),
    )
    restricted_id = uuid.UUID(created.json()["id"])
    other_user = User(email=f"other-{uuid.uuid4().hex[:8]}@example.com", password_hash="x")
    session.add(other_user)
    await session.flush()

    await _add_memory(
        session,
        workspace_id=first.id,
        owner_id=first.owner_id,
        scope_type="channel",
        scope_id=first.channel_id,
        content="redis cache decision",
    )
    await _add_memory(
        session,
        workspace_id=first.id,
        owner_id=first.owner_id,
        scope_type="channel",
        scope_id=restricted_id,
        content="restricted-secret redis detail",
    )
    await _add_memory(
        session,
        workspace_id=first.id,
        owner_id=first.owner_id,
        scope_type="user",
        scope_id=other_user.id,
        content="private-secret",
    )
    await _add_memory(
        session,
        workspace_id=first.id,
        owner_id=first.owner_id,
        scope_type="workspace",
        scope_id=first.id,
        content="workspace-wide redis fact",
    )
    await _add_memory(
        session,
        workspace_id=second.id,
        owner_id=second.owner_id,
        scope_type="channel",
        scope_id=second.channel_id,
        content="other-workspace-secret redis",
    )
    await session.commit()

    hits = await search_memory(
        session,
        workspace_id=first.id,
        user_id=first.member_id,
        query="redis secret",
        limit=10,
        query_embedding=VECTOR,
    )
    contents = {hit.content for hit in hits}
    assert "restricted-secret redis detail" not in contents
    assert "private-secret" not in contents
    assert "other-workspace-secret redis" not in contents
    assert "redis cache decision" in contents
    assert "workspace-wide redis fact" in contents


async def test_non_member_cannot_search_memory(session, seeded_workspace):
    await _add_memory(
        session,
        workspace_id=seeded_workspace.id,
        owner_id=seeded_workspace.owner_id,
        scope_type="workspace",
        scope_id=seeded_workspace.id,
        content="workspace-only redis fact",
    )
    outsider = User(email=f"nonmember-{uuid.uuid4().hex[:8]}@example.com", password_hash="x")
    session.add(outsider)
    await session.commit()

    hits = await search_memory(
        session,
        workspace_id=seeded_workspace.id,
        user_id=outsider.id,
        query="redis",
        query_embedding=VECTOR,
    )

    assert hits == []


async def test_keyword_only_and_vector_only(session, seeded_workspace):
    await _add_memory(
        session,
        workspace_id=seeded_workspace.id,
        owner_id=seeded_workspace.member_id,
        scope_type="channel",
        scope_id=seeded_workspace.channel_id,
        content="keyword-match deployment",
        embedding=None,
    )
    await _add_memory(
        session,
        workspace_id=seeded_workspace.id,
        owner_id=seeded_workspace.member_id,
        scope_type="channel",
        scope_id=seeded_workspace.channel_id,
        content="alpha beta gamma",
    )
    await session.commit()

    keyword_hits = await search_memory(
        session,
        workspace_id=seeded_workspace.id,
        user_id=seeded_workspace.member_id,
        query="keyword-match",
        query_embedding=VECTOR,
    )
    assert any(hit.content == "keyword-match deployment" for hit in keyword_hits)

    vector_hits = await search_memory(
        session,
        workspace_id=seeded_workspace.id,
        user_id=seeded_workspace.member_id,
        query="zzzz-no-keyword",
        query_embedding=VECTOR,
    )
    assert any(hit.content == "alpha beta gamma" for hit in vector_hits)


async def test_embedding_model_is_pinned(session, seeded_workspace):
    await _add_memory(
        session,
        workspace_id=seeded_workspace.id,
        owner_id=seeded_workspace.member_id,
        scope_type="channel",
        scope_id=seeded_workspace.channel_id,
        content="old model secret",
        embedding_model="old-embedding-model",
    )
    await session.commit()
    hits = await search_memory(
        session,
        workspace_id=seeded_workspace.id,
        user_id=seeded_workspace.member_id,
        query="old model secret",
        query_embedding=VECTOR,
    )
    assert hits == []


async def test_rls_hides_other_workspace_memory(session, seeded_two_workspaces):
    first, second = seeded_two_workspaces
    await _add_memory(
        session,
        workspace_id=first.id,
        owner_id=first.owner_id,
        scope_type="workspace",
        scope_id=first.id,
        content="first only",
    )
    await _add_memory(
        session,
        workspace_id=second.id,
        owner_id=second.owner_id,
        scope_type="workspace",
        scope_id=second.id,
        content="second only",
    )
    await session.commit()
    await set_request_context(session, user_id=second.owner_id, workspace_id=second.id)
    rows = (await session.execute(select(MemoryItem))).scalars().all()
    assert {row.content for row in rows} == {"second only"}


class FakeEmbedder:
    name = "fake"

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.2] * DIM for _ in texts]


async def test_index_memory_with_provider(session, seeded_workspace):
    chunks = [MemoryChunk(content="one"), MemoryChunk(content="two")]
    ids = await index_memory(
        session,
        chunks,
        workspace_id=seeded_workspace.id,
        scope_type="channel",
        scope_id=seeded_workspace.channel_id,
        source_type="message",
        source_id=uuid.uuid4(),
        author_id=seeded_workspace.member_id,
        provider=FakeEmbedder(),
    )
    await session.commit()
    assert len(ids) == 2
    hits = await search_memory(
        session,
        workspace_id=seeded_workspace.id,
        user_id=seeded_workspace.member_id,
        query="one",
        query_embedding=[0.2] * DIM,
    )
    assert {hit.content for hit in hits} == {"one", "two"}


def test_chunking_has_overlap_and_limits():
    text = "a" * 5000
    chunks = chunk_text(text, max_chars=1600, overlap=240)
    assert len(chunks) >= 4
    assert all(len(chunk.content) <= 1600 for chunk in chunks)
    assert chunks[0].content[-10:] in chunks[1].content[:300]
