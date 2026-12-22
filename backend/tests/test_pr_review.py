from __future__ import annotations

import uuid

from sqlalchemy import select

from app.core.db import set_request_context
from app.models.memory import MemoryItem
from app.models.provider_key import ProviderKey
from app.models.repository import Repository, RepositoryWorkspace
from app.services.key_vault import encrypt_key
from app.services.pr_review import review_pr, summarize_diff
from app.services.providers.base import TextDelta


async def _repo(session, seeded_workspace, *, github_repo_id=1234, full_name="acme/widgets"):
    await set_request_context(
        session, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
    )
    repository = Repository(
        workspace_id=seeded_workspace.id,
        github_repo_id=github_repo_id,
        installation_id=42,
        full_name=full_name,
        default_branch="main",
        status="indexed",
        ignore_patterns=[],
        created_by=seeded_workspace.owner_id,
    )
    session.add(repository)
    await session.flush()
    session.add(RepositoryWorkspace(repository_id=repository.id, workspace_id=seeded_workspace.id))
    await session.commit()
    return repository


async def _key(session, seeded_workspace):
    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    encrypted = encrypt_key("AIza" + "k" * 35)
    session.add(
        ProviderKey(
            workspace_id=None,
            owner_type="user",
            owner_id=seeded_workspace.member_id,
            provider="gemini",
            tier="free",
            ciphertext=encrypted.ciphertext,
            key_version=encrypted.key_version,
            last4="kkkk",
        )
    )
    await session.commit()


class FakeGitHub:
    def __init__(self, diff: str):
        self.diff = diff
        self.calls: list[tuple[str, str]] = []

    async def get_pull(self, full_name, number):
        self.calls.append(("GET", "pull"))
        return {"number": number, "title": "Add cache", "body": "Closes #1"}

    async def get_pull_files(self, full_name, number):
        self.calls.append(("GET", "files"))
        return [{"filename": "src/app.py"}, {"filename": "auth/session.py"}]

    async def get_diff(self, full_name, number):
        self.calls.append(("GET", "diff"))
        return self.diff


async def test_large_diff_is_summarized_and_memory_is_linked(
    session, seeded_workspace, monkeypatch
):
    repository = await _repo(session, seeded_workspace)
    await _key(session, seeded_workspace)
    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    session.add(
        MemoryItem(
            workspace_id=seeded_workspace.id,
            source_type="repo",
            source_id=uuid.uuid4(),
            scope_type="workspace",
            scope_id=seeded_workspace.id,
            content="team memory: sessions use Redis",
            embedding=[0.1] * 768,
            embedding_model="gemini-embedding-001",
            repo_ref={"repository_id": str(repository.id), "path": "auth/session.py"},
        )
    )
    await session.commit()

    other = await _repo(session, seeded_workspace, github_repo_id=5678, full_name="acme/other")
    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    session.add(
        MemoryItem(
            workspace_id=seeded_workspace.id,
            source_type="repo",
            source_id=uuid.uuid4(),
            scope_type="workspace",
            scope_id=seeded_workspace.id,
            content="other repository secret should not be linked",
            embedding=[0.1] * 768,
            embedding_model="gemini-embedding-001",
            repo_ref={"repository_id": str(other.id), "path": "auth/session.py"},
        )
    )
    await session.commit()

    large = "".join(
        f"diff --git a/file{i}.py b/file{i}.py\n" + ("context\n" * 1000) for i in range(20)
    )
    fake = FakeGitHub(large)
    monkeypatch.setattr("app.services.pr_review.GitHubClient", lambda installation_id: fake)
    captured: dict = {}

    async def fake_generate(messages, keys, *, stream=True):
        captured["max"] = max(len(message.content) for message in messages)
        captured["text"] = messages[1].content
        yield TextDelta(text="Looks good [S1]", provider="gemini")

    monkeypatch.setattr("app.services.pr_review.generate_with_fallback", fake_generate)
    sink: dict = {}
    chunks = [
        chunk.text
        async for chunk in review_pr(
            repository.id,
            42,
            seeded_workspace.member_id,
            seeded_workspace.channel_id,
            sink=sink,
        )
    ]
    assert chunks == ["Looks good [S1]"]
    assert captured["max"] <= 60_000
    assert "team memory: sessions use Redis" in captured["text"]
    assert "other repository secret" not in captured["text"]
    assert all(method == "GET" for method, _ in fake.calls)
    assert sink["hits"]


async def test_review_route_posts_agent_message(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    repository = await _repo(session, seeded_workspace)
    await _key(session, seeded_workspace)
    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    hit = MemoryItem(
        workspace_id=seeded_workspace.id,
        source_type="repo",
        source_id=uuid.uuid4(),
        scope_type="workspace",
        scope_id=seeded_workspace.id,
        content="team memory",
        embedding=[0.1] * 768,
        embedding_model="gemini-embedding-001",
        repo_ref={"repository_id": str(repository.id), "path": "src/app.py"},
    )
    session.add(hit)
    await session.commit()

    fake = FakeGitHub("diff --git a/src/app.py b/src/app.py\n+print('x')\n")
    monkeypatch.setattr("app.services.pr_review.GitHubClient", lambda installation_id: fake)

    async def fake_generate(messages, keys, *, stream=True):
        yield TextDelta(text="Safe [S1] but [S99].", provider="gemini")

    monkeypatch.setattr("app.services.pr_review.generate_with_fallback", fake_generate)
    response = await client.post(
        f"/repositories/{repository.id}/pulls/42/review",
        json={"channel_id": str(seeded_workspace.channel_id)},
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["body"] == "Safe [S1] but."
    assert payload["author_type"] == "agent"
    assert [citation["id"] for citation in payload["citations"]] == ["S1"]


async def test_review_route_queues_streaming_job_outside_inline_mode(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    from types import SimpleNamespace

    from app.core.db import SessionLocal
    from app.models.message import Message
    from app.models.usage import UsageRecord
    from app.workers.pr_review import run_pr_review_job

    repository = await _repo(session, seeded_workspace)
    await _key(session, seeded_workspace)
    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    session.add(
        MemoryItem(
            workspace_id=seeded_workspace.id,
            source_type="repo",
            source_id=uuid.uuid4(),
            scope_type="workspace",
            scope_id=seeded_workspace.id,
            content="team memory for async review",
            embedding=[0.1] * 768,
            embedding_model="gemini-embedding-001",
            repo_ref={"repository_id": str(repository.id), "path": "src/app.py"},
        )
    )
    await session.commit()
    queued: list[dict] = []
    generated = False

    async def capture_enqueue(**kwargs):
        queued.append(kwargs)

    async def fake_generate(messages, keys, *, stream=True):
        nonlocal generated
        generated = True
        yield TextDelta(text="Safe [S1] but [S99].", provider="gemini")

    fake = FakeGitHub("diff --git a/src/app.py b/src/app.py\n+print('x')\n")
    monkeypatch.setattr(
        "app.api.routes.github.get_settings",
        lambda: SimpleNamespace(run_jobs_inline=False),
    )
    monkeypatch.setattr("app.api.routes.github.enqueue_pr_review", capture_enqueue)
    monkeypatch.setattr("app.services.pr_review.GitHubClient", lambda installation_id: fake)
    monkeypatch.setattr("app.services.pr_review.generate_with_fallback", fake_generate)

    response = await client.post(
        f"/repositories/{repository.id}/pulls/42/review",
        json={"channel_id": str(seeded_workspace.channel_id)},
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["status"] == "streaming"
    assert payload["author_type"] == "agent"
    assert queued and queued[0]["pr_number"] == 42
    assert generated is False

    await run_pr_review_job(
        repository.id,
        42,
        seeded_workspace.member_id,
        seeded_workspace.channel_id,
        queued[0]["message_id"],
    )

    async with SessionLocal() as check:
        await set_request_context(
            check, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
        )
        message = await check.scalar(select(Message).where(Message.id == queued[0]["message_id"]))
        usage = await check.scalar(
            select(UsageRecord).where(UsageRecord.request_type == "pr_review")
        )
    assert message is not None
    assert message.status == "complete"
    assert message.body == "Safe [S1] but."
    assert [citation["id"] for citation in message.citations] == ["S1"]
    assert usage is not None


def test_summarize_diff_respects_hard_limit():
    diff = "".join(f"diff --git a/secret_{i}.py b/secret_{i}.py\n" + "z" * 3000 for i in range(40))
    summary = summarize_diff(diff, max_chars=20_000)
    assert len(summary) <= 20_000
    assert "diff truncated" in summary
