from __future__ import annotations

import uuid
from urllib.parse import quote

from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import SessionLocal, set_request_context
from app.models.decision import Decision
from app.models.memory import MemoryItem
from app.models.reaction import ChannelRead, MessageReaction
from app.models.repository import RepoDocument, Repository, RepositoryWorkspace
from app.models.usage import UsageRecord
from app.models.user import User
from app.services.agent import _load_keys
from app.services.providers.base import TextDelta
from app.workers.decisions import generate_decision_proposal

DIM = get_settings().embedding_dim


async def _create_user(session, email: str | None = None) -> User:
    user = User(
        email=email or f"p1-{uuid.uuid4().hex[:10]}@example.com",
        password_hash="x",
    )
    session.add(user)
    await session.commit()
    return user


async def _post_message(client, workspace, member_id, auth_headers, body="hello"):
    response = await client.post(
        f"/channels/{workspace.channel_id}/messages",
        json={"client_id": uuid.uuid4().hex, "body": body},
        headers=auth_headers(member_id),
    )
    assert response.status_code == 201, response.text
    return response.json()


# Workspace settings and workspace-scoped provider keys (F4, F24)


async def test_workspace_settings_are_admin_editable_and_member_readable(
    client, seeded_workspace, auth_headers
):
    owner_headers = auth_headers(seeded_workspace.owner_id)
    member_headers = auth_headers(seeded_workspace.member_id)
    created = await client.post("/workspaces", json={"name": "Settings"}, headers=owner_headers)
    assert created.status_code == 201
    assert created.json()["settings"] == {
        "allowed_providers": ["gemini", "groq"],
        "allow_free_tier_keys": True,
        "default_share_scope": "channel",
        "decision_alerts": True,
    }

    member_patch = await client.patch(
        f"/workspaces/{seeded_workspace.id}",
        json={"settings": {"allowed_providers": ["groq"]}},
        headers=member_headers,
    )
    assert member_patch.status_code == 403

    patched = await client.patch(
        f"/workspaces/{seeded_workspace.id}",
        json={
            "name": "Settings Renamed",
            "settings": {
                "allowed_providers": ["groq"],
                "allow_free_tier_keys": False,
                "default_share_scope": "workspace",
            },
        },
        headers=owner_headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Settings Renamed"
    assert patched.json()["settings"] == {
        "allowed_providers": ["groq"],
        "allow_free_tier_keys": False,
        "default_share_scope": "workspace",
        "decision_alerts": True,
    }
    shown = await client.get(f"/workspaces/{seeded_workspace.id}", headers=member_headers)
    assert shown.status_code == 200
    assert shown.json()["settings"]["allowed_providers"] == ["groq"]

    alias = await client.patch(
        f"/workspaces/{seeded_workspace.id}/settings",
        json={"default_share_scope": "workspace"},
        headers=owner_headers,
    )
    assert alias.status_code == 200, alias.text
    assert alias.json()["settings"]["default_share_scope"] == "workspace"
    assert alias.json()["settings"]["allowed_providers"] == ["groq"]
    member_alias = await client.patch(
        f"/workspaces/{seeded_workspace.id}/settings",
        json={"default_share_scope": "channel"},
        headers=member_headers,
    )
    assert member_alias.status_code == 403


async def test_workspace_keys_admin_management_and_settings_enforcement(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    async def fake_validate(provider: str, plaintext: str) -> bool:
        return True

    monkeypatch.setattr("app.api.routes.workspace_keys.validate_key", fake_validate)
    owner_headers = auth_headers(seeded_workspace.owner_id)
    member_headers = auth_headers(seeded_workspace.member_id)
    url = f"/workspaces/{seeded_workspace.id}/keys"
    key = "gsk_" + "a" * 32

    member_list = await client.get(url, headers=member_headers)
    assert member_list.status_code == 403
    member_create = await client.post(
        url,
        json={"provider": "gemini", "key": "AIza" + "b" * 35, "tier": "free"},
        headers=member_headers,
    )
    assert member_create.status_code == 403

    patched = await client.patch(
        f"/workspaces/{seeded_workspace.id}",
        json={
            "settings": {
                "allowed_providers": ["groq"],
                "allow_free_tier_keys": False,
            }
        },
        headers=owner_headers,
    )
    assert patched.status_code == 200, patched.text

    disallowed = await client.post(
        url,
        json={"provider": "gemini", "key": "AIza" + "b" * 35, "tier": "paid"},
        headers=owner_headers,
    )
    assert disallowed.status_code == 422
    free_disallowed = await client.post(
        url,
        json={"provider": "groq", "key": key, "tier": "free"},
        headers=owner_headers,
    )
    assert free_disallowed.status_code == 422

    created = await client.post(
        url,
        json={"provider": "groq", "key": key, "tier": "paid"},
        headers=owner_headers,
    )
    assert created.status_code == 201, created.text
    assert created.json()["masked"] == "••••aaaa"
    assert key not in created.text
    listed = await client.get(url, headers=owner_headers)
    assert [row["id"] for row in listed.json()] == [created.json()["id"]]

    # Workspace settings filter provider/tier selection in the agent service.
    async with SessionLocal() as check:
        keys = await _load_keys(check, seeded_workspace.id, seeded_workspace.member_id)
        assert [(item.provider, item.tier) for item in keys] == [("groq", "paid")]

    await client.patch(
        f"/workspaces/{seeded_workspace.id}",
        json={"settings": {"allowed_providers": ["gemini"]}},
        headers=owner_headers,
    )
    async with SessionLocal() as check:
        assert await _load_keys(check, seeded_workspace.id, seeded_workspace.member_id) == []

    await client.patch(
        f"/workspaces/{seeded_workspace.id}",
        json={
            "settings": {
                "allowed_providers": ["gemini", "groq"],
                "allow_free_tier_keys": True,
            }
        },
        headers=owner_headers,
    )
    free_key = await client.post(
        url,
        json={"provider": "groq", "key": "gsk_" + "c" * 32, "tier": "free"},
        headers=owner_headers,
    )
    assert free_key.status_code == 201, free_key.text
    await client.patch(
        f"/workspaces/{seeded_workspace.id}",
        json={"settings": {"allow_free_tier_keys": False}},
        headers=owner_headers,
    )
    async with SessionLocal() as check:
        keys = await _load_keys(check, seeded_workspace.id, seeded_workspace.member_id)
        assert [(item.provider, item.tier) for item in keys] == [("groq", "paid")]

    deleted = await client.delete(f"{url}/{created.json()['id']}", headers=owner_headers)
    assert deleted.status_code == 204
    remaining = await client.get(url, headers=owner_headers)
    assert [row["id"] for row in remaining.json()] == [free_key.json()["id"]]


# Reactions, unread counts, read receipts (F10)


async def test_reactions_are_idempotent_aggregated_and_removable(
    client, seeded_workspace, auth_headers
):
    member_headers = auth_headers(seeded_workspace.member_id)
    owner_headers = auth_headers(seeded_workspace.owner_id)
    message = await _post_message(
        client, seeded_workspace, seeded_workspace.member_id, auth_headers, "react to me"
    )
    url = f"/channels/{seeded_workspace.channel_id}/messages/{message['id']}/reactions"

    first = await client.post(url, json={"emoji": "👍"}, headers=member_headers)
    assert first.status_code == 201, first.text
    assert first.json()["count"] == 1
    again = await client.post(url, json={"emoji": "👍"}, headers=member_headers)
    assert again.json()["count"] == 1
    second = await client.post(url, json={"emoji": "👍"}, headers=owner_headers)
    assert second.json()["count"] == 2
    assert set(second.json()["user_ids"]) == {
        str(seeded_workspace.member_id),
        str(seeded_workspace.owner_id),
    }

    history = await client.get(
        f"/channels/{seeded_workspace.channel_id}/messages", headers=member_headers
    )
    assert history.json()[0]["reactions"][0]["emoji"] == "👍"
    assert history.json()[0]["reactions"][0]["count"] == 2

    removed = await client.delete(f"{url}/{quote('👍')}", headers=owner_headers)
    assert removed.status_code == 204
    remaining = await client.get(url, headers=member_headers)
    assert remaining.json()[0]["count"] == 1

    outsider = await _create_user_in_new_session()
    denied = await client.post(url, json={"emoji": "👍"}, headers=auth_headers(outsider.id))
    assert denied.status_code == 404


async def _create_user_in_new_session() -> User:
    async with SessionLocal() as session:
        user = User(email=f"p1-outsider-{uuid.uuid4().hex[:8]}@example.com", password_hash="x")
        session.add(user)
        await session.commit()
        return user


async def test_unread_counts_and_read_receipts_per_channel(client, seeded_workspace, auth_headers):
    owner_headers = auth_headers(seeded_workspace.owner_id)
    member_headers = auth_headers(seeded_workspace.member_id)
    first = await _post_message(
        client, seeded_workspace, seeded_workspace.member_id, auth_headers, "first"
    )

    unread = await client.get(f"/workspaces/{seeded_workspace.id}/unread", headers=owner_headers)
    assert unread.status_code == 200
    by_channel = {row["channel_id"]: row for row in unread.json()}
    assert by_channel[str(seeded_workspace.channel_id)]["unread_count"] == 1

    own_unread = await client.get(
        f"/workspaces/{seeded_workspace.id}/unread", headers=member_headers
    )
    assert own_unread.json()[0]["unread_count"] == 0

    ack = await client.post(
        f"/channels/{seeded_workspace.channel_id}/read",
        json={"message_id": first["id"]},
        headers=owner_headers,
    )
    assert ack.status_code == 200, ack.text
    assert ack.json()["unread_count"] == 0
    assert ack.json()["last_read_message_id"] == first["id"]
    assert (
        await client.get(f"/channels/{seeded_workspace.channel_id}/unread", headers=owner_headers)
    ).json()["unread_count"] == 0

    await _post_message(
        client, seeded_workspace, seeded_workspace.member_id, auth_headers, "second"
    )
    assert (
        await client.get(f"/channels/{seeded_workspace.channel_id}/unread", headers=owner_headers)
    ).json()["unread_count"] == 1

    restricted = await client.post(
        f"/workspaces/{seeded_workspace.id}/channels",
        json={"name": "restricted-read", "visibility": "restricted"},
        headers=owner_headers,
    )
    restricted_id = restricted.json()["id"]
    await client.post(
        f"/channels/{restricted_id}/messages",
        json={"client_id": "restricted-read-msg", "body": "private"},
        headers=owner_headers,
    )
    assert (
        await client.get(f"/channels/{restricted_id}/unread", headers=member_headers)
    ).status_code == 404
    member_list = await client.get(
        f"/workspaces/{seeded_workspace.id}/unread", headers=member_headers
    )
    assert restricted_id not in {row["channel_id"] for row in member_list.json()}


# Workspace search and usage dashboard (F18, F26)


async def test_workspace_search_and_usage_dashboard(
    client, session, seeded_workspace, auth_headers
):
    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    session.add(
        MemoryItem(
            workspace_id=seeded_workspace.id,
            source_type="message",
            source_id=uuid.uuid4(),
            scope_type="channel",
            scope_id=seeded_workspace.channel_id,
            author_id=seeded_workspace.member_id,
            content="redis deployment rollout notes",
            embedding=[0.1] * DIM,
            embedding_model=get_settings().gemini_embedding_model,
            repo_ref={"path": "src/cache.py", "commit_sha": "a" * 40},
        )
    )
    session.add_all(
        [
            UsageRecord(
                workspace_id=seeded_workspace.id,
                user_id=seeded_workspace.member_id,
                provider="gemini",
                request_type="agent_reply",
                input_tokens=100,
                output_tokens=20,
            ),
            UsageRecord(
                workspace_id=seeded_workspace.id,
                user_id=seeded_workspace.owner_id,
                provider="groq",
                request_type="pr_review",
                input_tokens=50,
                output_tokens=10,
            ),
        ]
    )
    await session.commit()

    member_headers = auth_headers(seeded_workspace.member_id)
    search = await client.get(
        f"/workspaces/{seeded_workspace.id}/search?q=redis", headers=member_headers
    )
    assert search.status_code == 200, search.text
    assert any("redis deployment" in hit["content"] for hit in search.json())
    assert search.json()[0]["repo_ref"]["commit_sha"] == "a" * 40

    await _post_message(
        client,
        seeded_workspace,
        seeded_workspace.member_id,
        auth_headers,
        "direct searchable phrase",
    )
    direct = await client.get(
        f"/workspaces/{seeded_workspace.id}/search?q=searchable", headers=member_headers
    )
    assert direct.status_code == 200, direct.text
    assert any(
        hit["source_type"] == "message" and "searchable" in hit["content"] for hit in direct.json()
    )

    member_usage = await client.get(
        f"/workspaces/{seeded_workspace.id}/usage", headers=member_headers
    )
    assert member_usage.status_code == 200, member_usage.text
    assert member_usage.json()["totals"] == {
        "requests": 1,
        "input_tokens": 100,
        "output_tokens": 20,
    }
    assert member_usage.json()["by_member"][0]["user_id"] == str(seeded_workspace.member_id)

    owner_usage = await client.get(
        f"/workspaces/{seeded_workspace.id}/usage",
        headers=auth_headers(seeded_workspace.owner_id),
    )
    assert owner_usage.json()["totals"] == {
        "requests": 2,
        "input_tokens": 150,
        "output_tokens": 30,
    }
    assert {row["provider"] for row in owner_usage.json()["by_provider"]} == {
        "gemini",
        "groq",
    }
    assert {row["request_type"] for row in owner_usage.json()["by_request_type"]} == {
        "agent_reply",
        "pr_review",
    }


# Decision log: proposal, confirmation, indexing (F19)


async def test_decision_create_confirm_and_inline_proposal(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    member_headers = auth_headers(seeded_workspace.member_id)
    message = await _post_message(
        client,
        seeded_workspace,
        seeded_workspace.member_id,
        auth_headers,
        "We agreed to use Redis for pubsub.",
    )
    indexed: list[dict] = []

    async def capture_index(**kwargs):
        indexed.append(kwargs)

    monkeypatch.setattr("app.api.routes.decisions.enqueue_decision_index", capture_index)

    manual = await client.post(
        f"/channels/{seeded_workspace.channel_id}/decisions",
        json={
            "title": "Use Redis",
            "summary": "Redis will handle pubsub.",
            "source_message_ids": [message["id"]],
        },
        headers=member_headers,
    )
    assert manual.status_code == 201, manual.text
    decision_id = manual.json()["id"]
    assert manual.json()["status"] == "proposed"
    assert manual.json()["source_message_ids"] == [message["id"]]

    confirmed = await client.post(
        f"/channels/{seeded_workspace.channel_id}/decisions/{decision_id}/confirm",
        headers=member_headers,
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"
    assert confirmed.json()["confirmed_by"] == str(seeded_workspace.member_id)
    assert indexed and indexed[0]["decision_id"] == uuid.UUID(decision_id)

    listed = await client.get(
        f"/workspaces/{seeded_workspace.id}/decisions?status=confirmed",
        headers=member_headers,
    )
    assert [row["id"] for row in listed.json()] == [decision_id]

    async def fake_keys(*args, **kwargs):
        return [object()]

    async def fake_generate(messages, keys, *, stream=True):
        yield TextDelta(text="Adopt Redis\n\nWe chose Redis for pubsub.", provider="gemini")

    monkeypatch.setattr("app.services.decisions._load_keys", fake_keys)
    monkeypatch.setattr("app.services.decisions.generate_with_fallback", fake_generate)
    monkeypatch.setattr(get_settings(), "run_jobs_inline", True)
    proposed = await client.post(
        f"/channels/{seeded_workspace.channel_id}/decisions/propose",
        json={"message_ids": [message["id"]]},
        headers=member_headers,
    )
    assert proposed.status_code == 201, proposed.text
    assert proposed.json()["title"] == "Adopt Redis"
    assert proposed.json()["summary"] == "We chose Redis for pubsub."
    assert proposed.json()["status"] == "proposed"


async def test_decision_proposal_requires_provider_key(
    client, seeded_workspace, auth_headers, monkeypatch
):
    member_headers = auth_headers(seeded_workspace.member_id)
    message = await _post_message(
        client, seeded_workspace, seeded_workspace.member_id, auth_headers
    )

    async def no_keys(*args, **kwargs):
        return []

    monkeypatch.setattr("app.services.decisions._load_keys", no_keys)
    monkeypatch.setattr(get_settings(), "run_jobs_inline", True)
    response = await client.post(
        f"/channels/{seeded_workspace.channel_id}/decisions/propose",
        json={"message_ids": [message["id"]]},
        headers=member_headers,
    )
    assert response.status_code == 422


async def test_async_decision_proposal_is_completed_by_worker(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    member_headers = auth_headers(seeded_workspace.member_id)
    message = await _post_message(
        client, seeded_workspace, seeded_workspace.member_id, auth_headers, "Use Postgres"
    )
    queued: list[dict] = []

    async def capture_queue(**kwargs):
        queued.append(kwargs)

    monkeypatch.setattr("app.api.routes.decisions.enqueue_decision_proposal", capture_queue)
    monkeypatch.setattr(get_settings(), "run_jobs_inline", False)
    response = await client.post(
        f"/channels/{seeded_workspace.channel_id}/decisions/propose",
        json={"message_ids": [message["id"]]},
        headers=member_headers,
    )
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "pending"
    decision_id = uuid.UUID(response.json()["id"])
    assert queued and queued[0]["decision_id"] == decision_id

    async def fake_generate(*args, **kwargs):
        return "Use Postgres", "The team chose Postgres."

    monkeypatch.setattr("app.workers.decisions.generate_decision_text", fake_generate)
    await generate_decision_proposal(
        seeded_workspace.id,
        seeded_workspace.channel_id,
        decision_id,
        seeded_workspace.member_id,
    )
    async with SessionLocal() as check:
        await set_request_context(
            check,
            user_id=seeded_workspace.member_id,
            workspace_id=seeded_workspace.id,
        )
        row = await check.get(Decision, decision_id)
        assert row is not None
        assert row.status == "proposed"
        assert row.title == "Use Postgres"
        assert row.summary == "The team chose Postgres."


async def test_new_tables_are_workspace_scoped_by_rls(client, seeded_two_workspaces, auth_headers):
    first, second = seeded_two_workspaces
    message = await _post_message(client, first, first.member_id, auth_headers)
    await client.post(
        f"/channels/{first.channel_id}/messages/{message['id']}/reactions",
        json={"emoji": "👍"},
        headers=auth_headers(first.member_id),
    )
    await client.post(
        f"/channels/{first.channel_id}/read",
        json={"message_id": message["id"]},
        headers=auth_headers(first.member_id),
    )
    await client.post(
        f"/channels/{first.channel_id}/decisions",
        json={"title": "First", "summary": "Only first", "source_message_ids": []},
        headers=auth_headers(first.member_id),
    )

    async with SessionLocal() as check:
        await set_request_context(check, user_id=second.owner_id, workspace_id=second.id)
        for model in (MessageReaction, ChannelRead, Decision):
            count = await check.scalar(select(func.count()).select_from(model))
            assert count == 0, model.__name__
        await set_request_context(check, user_id=first.member_id, workspace_id=first.id)
        for model in (MessageReaction, ChannelRead, Decision):
            count = await check.scalar(select(func.count()).select_from(model))
            assert count == 1, model.__name__


# Onboarding summaries (F20)


async def test_channel_and_repository_onboarding_summaries(
    client, session, seeded_workspace, auth_headers
):
    member_headers = auth_headers(seeded_workspace.member_id)
    await _post_message(
        client,
        seeded_workspace,
        seeded_workspace.member_id,
        auth_headers,
        "We shipped the API.",
    )
    decision = await client.post(
        f"/channels/{seeded_workspace.channel_id}/decisions",
        json={"title": "Ship API", "summary": "API is live.", "source_message_ids": []},
        headers=member_headers,
    )
    assert decision.status_code == 201
    await client.post(
        f"/channels/{seeded_workspace.channel_id}/decisions/{decision.json()['id']}/confirm",
        headers=member_headers,
    )
    channel_summary = await client.get(
        f"/channels/{seeded_workspace.channel_id}/onboarding-summary",
        headers=member_headers,
    )
    assert channel_summary.status_code == 200, channel_summary.text
    assert "Ship API" in channel_summary.json()["summary"]

    await set_request_context(
        session, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
    )
    repository = Repository(
        workspace_id=seeded_workspace.id,
        github_repo_id=555,
        installation_id=77,
        full_name="acme/onboard",
        default_branch="main",
        last_indexed_sha="a" * 40,
        status="indexed",
        ignore_patterns=[],
        created_by=seeded_workspace.owner_id,
    )
    session.add(repository)
    await session.flush()
    session.add(RepositoryWorkspace(repository_id=repository.id, workspace_id=seeded_workspace.id))
    session.add_all(
        [
            RepoDocument(
                workspace_id=seeded_workspace.id,
                repository_id=repository.id,
                kind="file",
                path="README.md",
                sha="1" * 40,
                content_hash="hash-1",
                content="# Onboard\nThis service powers onboarding.",
                metadata_json={},
            ),
            RepoDocument(
                workspace_id=seeded_workspace.id,
                repository_id=repository.id,
                kind="file",
                path="api/routes.py",
                sha="2" * 40,
                content_hash="hash-2",
                content="def health():\n    return 'ok'",
                metadata_json={},
            ),
        ]
    )
    await session.commit()

    summary = await client.get(
        f"/repositories/{repository.id}/onboarding-summary", headers=member_headers
    )
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["scope_type"] == "repository"
    assert "acme/onboard" in body["summary"]
    assert {module["module"] for module in body["modules"]} == {"api/", "root"}
    assert body["source_count"] == 2

    outsider = await _create_user(session)
    hidden = await client.get(
        f"/repositories/{repository.id}/onboarding-summary",
        headers=auth_headers(outsider.id),
    )
    assert hidden.status_code == 404


# Default share setting and repository traceability (F4, F14)


async def test_default_share_scope_uses_workspace_setting(
    client, seeded_workspace, auth_headers, monkeypatch
):
    from app.models.memory import MemoryItem as MemoryModel

    monkeypatch.setattr(get_settings(), "run_jobs_inline", True)

    async def no_agent(**kwargs):
        return None

    async def fake_embed(session, *, workspace_id, user_id, texts, provider=None):
        return [[0.1] * DIM for _ in texts]

    monkeypatch.setattr("app.api.routes.private_chat.enqueue_agent_job", no_agent)
    monkeypatch.setattr("app.services.memory.embed_texts", fake_embed)
    owner_headers = auth_headers(seeded_workspace.owner_id)
    member_headers = auth_headers(seeded_workspace.member_id)
    await client.patch(
        f"/workspaces/{seeded_workspace.id}",
        json={"settings": {"default_share_scope": "workspace"}},
        headers=owner_headers,
    )
    conversation = await client.post(
        f"/workspaces/{seeded_workspace.id}/private-conversations",
        json={"title": "default share"},
        headers=member_headers,
    )
    message = await client.post(
        f"/private-conversations/{conversation.json()['id']}/messages",
        json={"body": "share by default scope"},
        headers=member_headers,
    )
    shared = await client.post(
        f"/private-conversations/{conversation.json()['id']}/share",
        json={"message_ids": [message.json()["id"]]},
        headers=member_headers,
    )
    assert shared.status_code == 201, shared.text
    assert shared.json()["target_scope_type"] == "workspace"
    assert shared.json()["target_scope_id"] == str(seeded_workspace.id)
    async with SessionLocal() as check:
        await set_request_context(
            check,
            user_id=seeded_workspace.member_id,
            workspace_id=seeded_workspace.id,
        )
        item = await check.scalar(select(MemoryModel))
        assert item is not None
        assert item.scope_type == "workspace"


async def test_indexed_message_records_commit_and_pr_traceability(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    from app.workers.messages import index_channel_message

    async def fake_embed(embed_session, *, workspace_id, user_id, texts, provider=None):
        return [[0.1] * DIM for _ in texts]

    monkeypatch.setattr("app.services.memory.embed_texts", fake_embed)
    message = await _post_message(
        client,
        seeded_workspace,
        seeded_workspace.member_id,
        auth_headers,
        "We merged deadbeef12345678 in PR #42.",
    )
    await index_channel_message(
        seeded_workspace.id,
        seeded_workspace.channel_id,
        uuid.UUID(message["id"]),
        seeded_workspace.member_id,
    )
    async with SessionLocal() as check:
        await set_request_context(
            check,
            user_id=seeded_workspace.member_id,
            workspace_id=seeded_workspace.id,
        )
        item = await check.scalar(
            select(MemoryItem).where(MemoryItem.source_id == uuid.UUID(message["id"]))
        )
        assert item is not None
        assert item.repo_ref["commit_sha"] == "deadbeef12345678"
        assert item.repo_ref["pr_number"] == 42


async def test_repository_memory_refs_include_commit_pr_and_issue_traceability(
    session, seeded_workspace, monkeypatch
):
    from app.services.github_indexer import RepoEntry, index_repository

    await set_request_context(
        session, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
    )
    repository = Repository(
        workspace_id=seeded_workspace.id,
        github_repo_id=888,
        installation_id=42,
        full_name="acme/trace",
        default_branch="main",
        status="connected",
        ignore_patterns=[],
        created_by=seeded_workspace.owner_id,
    )
    session.add(repository)
    await session.flush()
    session.add(RepositoryWorkspace(repository_id=repository.id, workspace_id=seeded_workspace.id))
    await session.commit()
    branch_sha = "c" * 40
    pull_sha = "d" * 40
    commit_sha = "e" * 40

    class TraceClient:
        def __init__(self, installation_id: int) -> None:
            self.installation_id = installation_id

        async def get_branch_sha(self, full_name: str, branch: str) -> str:
            return branch_sha

        async def get_tree(self, full_name: str, ref: str):
            return [RepoEntry(path="src/app.py", sha="filesha", size=20)]

        async def get_text(self, full_name: str, path: str, ref: str):
            return "def app():\n    return 1\n"

        async def list_issues(self, full_name: str):
            return [{"number": 3, "title": "Fix cache", "body": "cache bug"}]

        async def list_pulls(self, full_name: str):
            return [
                {
                    "number": 7,
                    "title": "Cache fix",
                    "body": "fixes issue",
                    "head": {"sha": pull_sha},
                }
            ]

        async def get_pull_files(self, full_name: str, number: int):
            return [{"filename": "frontend/src/app.tsx"}, {"filename": "backend/app/main.py"}]

        async def list_commits(self, full_name: str, ref: str):
            return [{"sha": commit_sha, "commit": {"message": "initial commit"}}]

    captured = []

    async def capture_chunks(session, chunks, **kwargs):
        captured.extend(chunks)
        return []

    monkeypatch.setattr("app.services.github_indexer.GitHubClient", TraceClient)
    monkeypatch.setattr("app.services.github_indexer.index_memory", capture_chunks)
    await index_repository(repository.id)

    refs_by_path = {
        (chunk.repo_ref or {}).get("path"): chunk.repo_ref for chunk in captured if chunk.repo_ref
    }
    file_ref = refs_by_path["src/app.py"]
    assert file_ref["repository_id"] == str(repository.id)
    assert file_ref["repository"] == "acme/trace"
    assert file_ref["document_kind"] == "file"
    assert file_ref["commit_sha"] == branch_sha
    assert refs_by_path["issues/3"]["issue_number"] == 3
    assert refs_by_path["pulls/7"]["pr_number"] == 7
    assert refs_by_path["pulls/7"]["commit_sha"] == pull_sha
    pull_text = next(c.content for c in captured if (c.repo_ref or {}).get("path") == "pulls/7")
    assert "Changed 2 files in backend/, frontend/." in pull_text
    assert "- frontend/src/app.tsx" in pull_text
    commit_ref = refs_by_path[f"commits/{commit_sha[:12]}"]
    assert commit_ref["commit_sha"] == commit_sha
    assert commit_ref["document_kind"] == "commit"
