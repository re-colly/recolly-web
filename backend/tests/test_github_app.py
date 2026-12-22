from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import set_request_context
from app.models.memory import MemoryItem
from app.models.provider_key import ProviderKey
from app.models.repository import (
    GitHubInstallation,
    RepoDocument,
    Repository,
    RepositoryWorkspace,
)
from app.models.user import User
from app.models.workspace import Workspace
from app.services.github_app import (
    GitHubAppSetupError,
    GitHubVerificationError,
    app_jwt,
    uninstall_app,
)
from app.services.github_indexer import RepoEntry, index_repository, should_index


@pytest.fixture(autouse=True)
def github_app_slug(monkeypatch):
    monkeypatch.setattr(get_settings(), "github_app_slug", "recolly-test")


async def _connect_repo(session, seeded_workspace, installation_id=42, repo_id=99):
    await set_request_context(
        session, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
    )
    repository = Repository(
        workspace_id=seeded_workspace.id,
        github_repo_id=repo_id,
        installation_id=installation_id,
        full_name="acme/widgets",
        default_branch="main",
        status="connected",
        ignore_patterns=[],
        created_by=seeded_workspace.owner_id,
    )
    session.add(repository)
    await session.flush()
    session.add(RepositoryWorkspace(repository_id=repository.id, workspace_id=seeded_workspace.id))
    await session.commit()
    return repository


async def test_unsigned_webhook_is_rejected(client):
    response = await client.post(
        "/github/webhooks",
        content=b'{"installation":{"id":1}}',
        headers={
            "X-GitHub-Event": "push",
            "X-Hub-Signature-256": "sha256=bad",
        },
    )
    assert response.status_code == 401


async def test_valid_webhook_for_unlinked_installation_is_ignored(client, monkeypatch):
    monkeypatch.setattr(
        "app.api.routes.github.get_settings",
        lambda: SimpleNamespace(github_webhook_secret="secret"),
    )
    body = json.dumps({"installation": {"id": 999}}).encode()
    signature = "sha256=" + hmac.new(b"secret", body, hashlib.sha256).hexdigest()
    response = await client.post(
        "/github/webhooks",
        content=body,
        headers={
            "X-GitHub-Event": "push",
            "X-Hub-Signature-256": signature,
        },
    )
    assert response.status_code == 202


async def test_install_url_and_callback_link_installation(
    client, session, seeded_workspace, auth_headers
):
    owner_headers = auth_headers(seeded_workspace.owner_id)
    response = await client.get(
        f"/workspaces/{seeded_workspace.id}/github/install-url", headers=owner_headers
    )
    assert response.status_code == 200
    url = response.json()["url"]
    assert "installations/new" in url
    state = parse_qs(urlparse(url).query)["state"][0]

    member = await client.get(
        f"/workspaces/{seeded_workspace.id}/github/install-url",
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert member.status_code == 403

    callback = await client.get(f"/github/callback?installation_id=123&state={state}")
    assert callback.status_code == 303
    back = f"/w/{seeded_workspace.id}/settings/repos?github=connected"
    assert callback.headers["location"].endswith(back)
    row = await session.scalar(
        select(GitHubInstallation).where(GitHubInstallation.installation_id == 123)
    )
    assert row is not None
    assert row.workspace_id == seeded_workspace.id


async def test_callback_syncs_selected_repositories_when_app_configured(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    owner_headers = auth_headers(seeded_workspace.owner_id)
    started = await client.get(
        f"/workspaces/{seeded_workspace.id}/github/install-url", headers=owner_headers
    )
    state = parse_qs(urlparse(started.json()["url"]).query)["state"][0]
    queued: list[str] = []

    async def fake_enqueue(repository_id):
        queued.append(str(repository_id))

    async def fake_repos(installation_id: int):
        return [
            {
                "id": 901,
                "full_name": "acme/synced",
                "default_branch": "trunk",
            }
        ]

    monkeypatch.setattr("app.api.routes.github.github_app_configured", lambda: True)
    monkeypatch.setattr("app.api.routes.github.list_installation_repositories", fake_repos)
    monkeypatch.setattr("app.api.routes.github.enqueue_index", fake_enqueue)

    callback = await client.get(f"/github/callback?installation_id=777&state={state}")
    assert callback.headers["location"].endswith("?github=connected")
    assert len(queued) == 1

    from app.core.db import set_request_context

    await session.rollback()
    await set_request_context(
        session, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
    )
    repository = await session.scalar(select(Repository).where(Repository.github_repo_id == 901))
    assert repository is not None
    assert repository.full_name == "acme/synced"
    assert repository.default_branch == "trunk"
    assert queued == [str(repository.id)]
    mapping = await session.scalar(
        select(RepositoryWorkspace).where(RepositoryWorkspace.repository_id == repository.id)
    )
    assert mapping is not None


async def test_member_can_list_open_pull_requests(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    repository = await _connect_repo(session, seeded_workspace, repo_id=777)

    class FakePulls:
        def __init__(self, installation_id: int) -> None:
            self.installation_id = installation_id

        async def list_pulls(self, full_name: str, state: str = "all"):
            assert full_name == "acme/widgets"
            assert state == "open"
            return [
                {
                    "number": 12,
                    "title": "Harden auth",
                    "body": "Details",
                    "state": "open",
                    "draft": False,
                    "user": {"login": "octocat"},
                    "html_url": "https://github.com/acme/widgets/pull/12",
                    "head": {"ref": "feature/auth"},
                    "base": {"ref": "main"},
                    "created_at": "2026-12-01T10:00:00Z",
                    "updated_at": "2026-12-02T10:00:00Z",
                }
            ]

    monkeypatch.setattr("app.api.routes.github.GitHubClient", FakePulls)
    response = await client.get(
        f"/repositories/{repository.id}/pulls",
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert len(payload) == 1
    assert payload[0]["number"] == 12
    assert payload[0]["title"] == "Harden auth"
    assert payload[0]["author"] == "octocat"

    outsider = User(
        email=f"pulls-outsider-{seeded_workspace.member_email.split('@')[0]}@example.com",
        password_hash="x",
    )
    session.add(outsider)
    await session.commit()
    denied = await client.get(
        f"/repositories/{repository.id}/pulls",
        headers=auth_headers(outsider.id),
    )
    assert denied.status_code == 404


async def test_connect_repository_creates_lookup_and_queues_index(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    queued: list[str] = []

    async def fake_enqueue(repository_id):
        queued.append(str(repository_id))

    monkeypatch.setattr("app.api.routes.github.enqueue_index", fake_enqueue)
    await set_request_context(
        session, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
    )
    session.add(GitHubInstallation(workspace_id=seeded_workspace.id, installation_id=555))
    await session.commit()

    response = await client.post(
        f"/workspaces/{seeded_workspace.id}/repositories",
        json={
            "github_repo_id": 777,
            "installation_id": 555,
            "full_name": "acme/widgets",
            "default_branch": "main",
        },
        headers=auth_headers(seeded_workspace.owner_id),
    )
    assert response.status_code == 201, response.text
    repository_id = response.json()["id"]
    assert queued == [repository_id]
    mapping = await session.scalar(
        select(RepositoryWorkspace).where(RepositoryWorkspace.repository_id == UUID(repository_id))
    )
    assert mapping is not None

    listed = await client.get(
        f"/workspaces/{seeded_workspace.id}/repositories",
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert [item["id"] for item in listed.json()] == [repository_id]


async def test_callback_rejects_unverifiable_installation(
    client, seeded_workspace, auth_headers, monkeypatch
):
    owner_headers = auth_headers(seeded_workspace.owner_id)
    started = await client.get(
        f"/workspaces/{seeded_workspace.id}/github/install-url", headers=owner_headers
    )
    state = parse_qs(urlparse(started.json()["url"]).query)["state"][0]

    async def reject(installation_id: int) -> None:
        raise GitHubVerificationError("nope")

    monkeypatch.setattr("app.api.routes.github.verify_installation", reject)
    response = await client.get(f"/github/callback?installation_id=321&state={state}")
    assert response.headers["location"].endswith("?github=failed")


async def test_callback_without_a_valid_state_goes_to_the_app(client):
    for query in ("installation_id=321&setup_action=update", "installation_id=321&state=bad"):
        response = await client.get(f"/github/callback?{query}")
        assert response.status_code == 303
        assert response.headers["location"].endswith("/app")


async def test_callback_when_installation_belongs_to_another_workspace(
    client, session, seeded_workspace, auth_headers
):
    await set_request_context(session, user_id=seeded_workspace.owner_id)
    other = Workspace(name="Other", owner_id=seeded_workspace.owner_id)
    session.add(other)
    await session.flush()
    session.add(GitHubInstallation(workspace_id=other.id, installation_id=888))
    await session.commit()
    started = await client.get(
        f"/workspaces/{seeded_workspace.id}/github/install-url",
        headers=auth_headers(seeded_workspace.owner_id),
    )
    state = parse_qs(urlparse(started.json()["url"]).query)["state"][0]
    response = await client.get(f"/github/callback?installation_id=888&state={state}")
    assert response.headers["location"].endswith("?github=taken")


async def test_install_url_explains_when_github_is_not_set_up(
    client, seeded_workspace, auth_headers, monkeypatch
):
    monkeypatch.setattr(get_settings(), "github_app_slug", "")
    response = await client.get(
        f"/workspaces/{seeded_workspace.id}/github/install-url",
        headers=auth_headers(seeded_workspace.owner_id),
    )
    assert response.status_code == 409
    assert "set up" in response.json()["detail"]


async def test_connect_repository_rejects_repo_outside_installation(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    owner_headers = auth_headers(seeded_workspace.owner_id)
    await set_request_context(
        session, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
    )
    session.add(GitHubInstallation(workspace_id=seeded_workspace.id, installation_id=555))
    await session.commit()

    async def reject(installation_id: int, github_repo_id: int, full_name: str) -> None:
        raise GitHubVerificationError("nope")

    monkeypatch.setattr("app.api.routes.github.verify_repository_in_installation", reject)
    response = await client.post(
        f"/workspaces/{seeded_workspace.id}/repositories",
        json={
            "github_repo_id": 777,
            "installation_id": 555,
            "full_name": "acme/widgets",
        },
        headers=owner_headers,
    )
    assert response.status_code == 400


async def test_webhook_for_linked_repo_queues_index(client, session, seeded_workspace, monkeypatch):
    repository = await _connect_repo(session, seeded_workspace)
    await set_request_context(
        session, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
    )
    session.add(GitHubInstallation(workspace_id=seeded_workspace.id, installation_id=42))
    await session.commit()

    queued: list[str] = []

    async def fake_enqueue(repository_id):
        queued.append(str(repository_id))

    monkeypatch.setattr("app.workers.indexer.enqueue_index", fake_enqueue)
    monkeypatch.setattr(
        "app.api.routes.github.get_settings",
        lambda: SimpleNamespace(github_webhook_secret="secret"),
    )
    body = json.dumps(
        {
            "installation": {"id": 42},
            "repository": {"id": 99},
        }
    ).encode()
    signature = "sha256=" + hmac.new(b"secret", body, hashlib.sha256).hexdigest()
    response = await client.post(
        "/github/webhooks",
        content=body,
        headers={
            "X-GitHub-Event": "push",
            "X-Hub-Signature-256": signature,
        },
    )
    assert response.status_code == 202
    assert queued == [str(repository.id)]


class FakeClient:
    files = {
        ".env": "SECRET=1",
        ".env.local": "SECRET=2",
        "package-lock.json": "{}",
        "README.md": "# Widgets",
        "src/app.py": "def main():\n    return 1\n",
        "secrets.txt": "hidden",
    }

    def __init__(self, installation_id: int) -> None:
        self.installation_id = installation_id

    async def get_branch_sha(self, full_name: str, branch: str) -> str:
        return "a" * 40

    async def get_tree(self, full_name: str, ref: str):
        entries = [
            RepoEntry(path=path, sha=f"sha-{path}", size=len(content))
            for path, content in self.files.items()
        ]
        entries.append(RepoEntry(path=".gitignore", sha="sha-gitignore", size=20))
        return entries

    async def get_text(self, full_name: str, path: str, ref: str):
        if path == ".gitignore":
            return "secrets.txt\n"
        return self.files.get(path)

    async def list_issues(self, full_name: str):
        return []

    async def list_pulls(self, full_name: str):
        return []

    async def list_commits(self, full_name: str, ref: str):
        return [{"sha": "a" * 40, "commit": {"message": "initial"}}]


async def test_env_and_gitignore_files_are_never_indexed(session, seeded_workspace, monkeypatch):
    repository = await _connect_repo(session, seeded_workspace)
    monkeypatch.setattr("app.services.github_indexer.GitHubClient", FakeClient)

    async def no_index(*args, **kwargs):
        return []

    monkeypatch.setattr("app.services.github_indexer.index_memory", no_index)
    await index_repository(repository.id)

    await set_request_context(
        session, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
    )
    rows = (
        (
            await session.execute(
                select(RepoDocument).where(RepoDocument.repository_id == repository.id)
            )
        )
        .scalars()
        .all()
    )
    paths = {row.path for row in rows}
    assert ".env" not in paths
    assert ".env.local" not in paths
    assert "package-lock.json" not in paths
    assert "secrets.txt" not in paths
    assert "README.md" in paths
    assert "src/app.py" in paths
    assert "commits/" + "a" * 12 in paths


async def test_indexer_redacts_secrets_before_storage(session, seeded_workspace, monkeypatch):
    repository = await _connect_repo(session, seeded_workspace)

    class SecretClient(FakeClient):
        files = {"config.txt": "token ghp_" + "a" * 36}

    monkeypatch.setattr("app.services.github_indexer.GitHubClient", SecretClient)

    async def no_index(*args, **kwargs):
        return []

    monkeypatch.setattr("app.services.github_indexer.index_memory", no_index)
    await index_repository(repository.id)

    await set_request_context(
        session, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
    )
    row = await session.scalar(
        select(RepoDocument).where(
            RepoDocument.repository_id == repository.id,
            RepoDocument.path == "config.txt",
        )
    )
    assert row is not None
    assert "ghp_" not in row.content
    assert "[REDACTED:github_token]" in row.content


async def test_indexer_redacts_secrets_in_metadata(session, seeded_workspace, monkeypatch):
    repository = await _connect_repo(session, seeded_workspace)
    secret = "ghp_" + "b" * 36

    class SecretMetadataClient(FakeClient):
        async def list_issues(self, full_name: str):
            return [{"number": 1, "title": "bug", "body": f"secret {secret}"}]

        async def list_pulls(self, full_name: str):
            return [{"number": 2, "title": "fix", "body": f"secret {secret}"}]

        async def list_commits(self, full_name: str, ref: str):
            return [{"sha": "b" * 40, "commit": {"message": f"commit {secret}"}}]

    monkeypatch.setattr("app.services.github_indexer.GitHubClient", SecretMetadataClient)

    async def no_index(*args, **kwargs):
        return []

    monkeypatch.setattr("app.services.github_indexer.index_memory", no_index)
    await index_repository(repository.id)

    await set_request_context(
        session, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
    )
    rows = (
        (
            await session.execute(
                select(RepoDocument).where(RepoDocument.repository_id == repository.id)
            )
        )
        .scalars()
        .all()
    )
    by_path = {row.path: row.content for row in rows}
    assert secret not in by_path["issues/1"]
    assert secret not in by_path["pulls/2"]
    assert secret not in by_path["commits/" + "b" * 12]


def test_should_index_rules():
    assert should_index("src/app.py", size=10)
    assert not should_index(".env", size=10)
    assert not should_index("nested/.env.local", size=10)
    assert not should_index("node_modules/pkg/index.js", size=10)
    assert not should_index("big.bin", size=2_000_000)
    assert not should_index("image.png", size=10)
    assert not should_index("secret.txt", size=10, ignore_patterns=["secret.txt"])


async def _repository_memory(session, seeded_workspace):
    await session.rollback()
    await set_request_context(
        session, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
    )
    return (await session.scalars(select(MemoryItem).where(MemoryItem.source_type == "repo"))).all()


async def test_repository_is_searchable_without_embeddings_and_gets_them_later(
    session, seeded_workspace, monkeypatch
):
    repository = await _connect_repo(session, seeded_workspace)
    monkeypatch.setattr("app.services.github_indexer.GitHubClient", FakeClient)
    await index_repository(repository.id)
    items = await _repository_memory(session, seeded_workspace)
    assert any("def main" in item.content for item in items)
    assert all(item.embedding is None for item in items)

    async def fake_embed(*args, texts, **kwargs):
        return [[0.1] * 768 for _ in texts]

    monkeypatch.setattr("app.services.memory.embed_texts", fake_embed)
    await index_repository(repository.id)
    again = await _repository_memory(session, seeded_workspace)
    assert len(again) == len(items)
    assert all(item.embedding is not None for item in again)


async def test_interrupted_read_continues_where_it_stopped(session, seeded_workspace, monkeypatch):
    repository = await _connect_repo(session, seeded_workspace)
    read: list[str] = []

    class FlakyClient(FakeClient):
        files = {f"src/{number}.py": f"value = {number}\n" for number in range(15)}
        broken = True

        async def get_text(self, full_name: str, path: str, ref: str):
            if self.broken and path == "src/14.py":
                raise httpx.ConnectError("connection lost")
            read.append(path)
            return await super().get_text(full_name, path, ref)

    async def fake_embed(*args, texts, **kwargs):
        return [[0.1] * 768 for _ in texts]

    monkeypatch.setattr("app.services.memory.embed_texts", fake_embed)
    monkeypatch.setattr("app.services.github_indexer.GitHubClient", FlakyClient)
    await index_repository(repository.id)
    await session.rollback()
    await set_request_context(session, workspace_id=seeded_workspace.id)
    await session.refresh(repository)
    assert repository.status == "failed"

    FlakyClient.broken = False
    read.clear()
    await index_repository(repository.id)
    await session.rollback()
    await set_request_context(session, workspace_id=seeded_workspace.id)
    await session.refresh(repository)
    assert repository.status == "indexed"
    assert "src/0.py" not in read
    assert "src/14.py" in read


async def test_two_reads_of_a_repository_take_turns(session, seeded_workspace, monkeypatch):
    repository = await _connect_repo(session, seeded_workspace)
    active = 0
    most_active = 0

    class SlowClient(FakeClient):
        async def get_branch_sha(self, full_name: str, branch: str) -> str:
            nonlocal active, most_active
            active += 1
            most_active = max(most_active, active)
            await asyncio.sleep(0.05)
            return await super().get_branch_sha(full_name, branch)

        async def list_commits(self, full_name: str, ref: str):
            nonlocal active
            active -= 1
            return await super().list_commits(full_name, ref)

    monkeypatch.setattr("app.services.github_indexer.GitHubClient", SlowClient)
    await asyncio.gather(index_repository(repository.id), index_repository(repository.id))
    await session.rollback()
    await set_request_context(session, workspace_id=seeded_workspace.id)
    await session.refresh(repository)
    assert repository.status == "indexed"
    assert most_active == 1


async def test_admin_can_read_a_repository_again(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    queued: list[str] = []

    async def fake_enqueue(repository_id):
        queued.append(str(repository_id))

    monkeypatch.setattr("app.api.routes.github.enqueue_index", fake_enqueue)
    repository = await _connect_repo(session, seeded_workspace)
    path = f"/workspaces/{seeded_workspace.id}/repositories/{repository.id}/index"
    member = await client.post(path, headers=auth_headers(seeded_workspace.member_id))
    assert member.status_code == 403
    owner = await client.post(path, headers=auth_headers(seeded_workspace.owner_id))
    assert owner.status_code == 202
    assert owner.json()["status"] == "indexing"
    assert queued == [str(repository.id)]
    listed = await client.get(
        f"/workspaces/{seeded_workspace.id}/repositories",
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert listed.json()[0]["documents_read"] == 0


async def _send_webhook(client, monkeypatch, event: str, payload: dict):
    monkeypatch.setattr(get_settings(), "github_webhook_secret", "secret")
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(b"secret", body, hashlib.sha256).hexdigest()
    response = await client.post(
        "/github/webhooks",
        content=body,
        headers={"X-GitHub-Event": event, "X-Hub-Signature-256": signature},
    )
    assert response.status_code == 202


async def _connected_github_ids(session, seeded_workspace) -> set[int]:
    await session.rollback()
    await set_request_context(session, workspace_id=seeded_workspace.id)
    return set(await session.scalars(select(Repository.github_repo_id)))


async def test_uninstalling_on_github_removes_repositories_and_their_memory(
    client, session, seeded_workspace, monkeypatch
):
    session.add(GitHubInstallation(workspace_id=seeded_workspace.id, installation_id=42))
    repository = await _connect_repo(session, seeded_workspace)
    await _connect_repo(session, seeded_workspace, installation_id=43, repo_id=100)
    monkeypatch.setattr("app.services.github_indexer.GitHubClient", FakeClient)
    await index_repository(repository.id)
    assert await _repository_memory(session, seeded_workspace)

    await _send_webhook(
        client, monkeypatch, "installation", {"action": "deleted", "installation": {"id": 42}}
    )
    assert await _connected_github_ids(session, seeded_workspace) == {100}
    assert not await _repository_memory(session, seeded_workspace)
    assert not await session.scalar(
        select(GitHubInstallation).where(GitHubInstallation.installation_id == 42)
    )


async def test_changing_the_picked_repositories_on_github_is_followed(
    client, session, seeded_workspace, monkeypatch
):
    session.add(GitHubInstallation(workspace_id=seeded_workspace.id, installation_id=42))
    await _connect_repo(session, seeded_workspace, repo_id=99)
    await _connect_repo(session, seeded_workspace, repo_id=100)
    queued: list[str] = []

    async def fake_enqueue(repository_id):
        queued.append(str(repository_id))

    async def fake_repos(installation_id: int):
        return [
            {"id": 100, "full_name": "acme/widgets", "default_branch": "main"},
            {"id": 101, "full_name": "acme/new", "default_branch": "trunk"},
        ]

    monkeypatch.setattr("app.workers.indexer.enqueue_index", fake_enqueue)
    monkeypatch.setattr("app.services.github_indexer.list_installation_repositories", fake_repos)
    await _send_webhook(
        client,
        monkeypatch,
        "installation_repositories",
        {
            "action": "added",
            "installation": {"id": 42},
            "repositories_added": [{"id": 101, "full_name": "acme/new"}],
            "repositories_removed": [{"id": 99, "full_name": "acme/widgets"}],
        },
    )
    assert await _connected_github_ids(session, seeded_workspace) == {100, 101}
    added = await session.scalar(select(Repository).where(Repository.github_repo_id == 101))
    assert added.default_branch == "trunk"
    assert queued == [str(added.id)]


async def test_installing_again_uses_the_new_installation(session, seeded_workspace):
    from app.services.repositories import add_installation_repositories

    repository = await _connect_repo(session, seeded_workspace, installation_id=42)
    await set_request_context(session, workspace_id=seeded_workspace.id)
    repository.status = "indexed"
    to_read = await add_installation_repositories(
        session,
        workspace_id=seeded_workspace.id,
        installation_id=77,
        selected=[{"id": 99, "full_name": "acme/widgets"}],
        created_by=None,
    )
    assert to_read == [repository.id]
    assert repository.installation_id == 77


async def test_admin_can_remove_a_repository(
    client, session, seeded_workspace, auth_headers
):
    repository = await _connect_repo(session, seeded_workspace)
    path = f"/workspaces/{seeded_workspace.id}/repositories/{repository.id}"
    member = await client.delete(path, headers=auth_headers(seeded_workspace.member_id))
    assert member.status_code == 403
    owner = await client.delete(path, headers=auth_headers(seeded_workspace.owner_id))
    assert owner.json() == {"uninstalled": None}
    assert await _connected_github_ids(session, seeded_workspace) == set()
    again = await client.delete(path, headers=auth_headers(seeded_workspace.owner_id))
    assert again.status_code == 404


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (GitHubAppSetupError("no key"), "failed_setup"),
        (401, "failed_setup"),
        (404, "failed_access"),
        (500, "failed"),
        (ValueError("surprise"), "failed"),
    ],
)
async def test_a_failed_read_says_who_can_fix_it(
    session, seeded_workspace, monkeypatch, error, expected
):
    repository = await _connect_repo(session, seeded_workspace)
    if isinstance(error, int):
        response = httpx.Response(error, request=httpx.Request("GET", "https://example.com"))
        error = httpx.HTTPStatusError("refused", request=response.request, response=response)

    class RefusedClient(FakeClient):
        async def get_branch_sha(self, full_name: str, branch: str) -> str:
            raise error

    monkeypatch.setattr("app.services.github_indexer.GitHubClient", RefusedClient)
    await index_repository(repository.id)
    await session.rollback()
    await set_request_context(session, workspace_id=seeded_workspace.id)
    await session.refresh(repository)
    assert repository.status == expected


def test_a_broken_app_key_is_a_setup_error(monkeypatch):
    monkeypatch.setattr(get_settings(), "github_app_id", "1")
    monkeypatch.setattr(get_settings(), "github_app_private_key", "-----BEGIN RSA PRIVATE KEY-----")
    with pytest.raises(GitHubAppSetupError):
        app_jwt()


async def test_a_saved_ai_key_that_cannot_be_opened_does_not_stop_reading(
    session, seeded_workspace, monkeypatch
):
    repository = await _connect_repo(session, seeded_workspace)
    await set_request_context(session, user_id=seeded_workspace.owner_id)
    session.add(
        ProviderKey(
            owner_type="user",
            owner_id=seeded_workspace.owner_id,
            provider="gemini",
            ciphertext=b"0" * 40,
            key_version=1,
            last4="0000",
            tier="free",
        )
    )
    await session.commit()
    monkeypatch.setattr("app.services.github_indexer.GitHubClient", FakeClient)
    await index_repository(repository.id)
    assert await _repository_memory(session, seeded_workspace)


@pytest.mark.parametrize("works", [True, False])
async def test_removing_the_last_repository_uninstalls_the_app(
    client, session, seeded_workspace, auth_headers, monkeypatch, works
):
    session.add(GitHubInstallation(workspace_id=seeded_workspace.id, installation_id=42))
    first = await _connect_repo(session, seeded_workspace, repo_id=99)
    last = await _connect_repo(session, seeded_workspace, repo_id=100)
    uninstalled: list[int] = []

    async def fake_uninstall(installation_id: int) -> bool:
        uninstalled.append(installation_id)
        return works

    monkeypatch.setattr("app.api.routes.github.uninstall_app", fake_uninstall)
    headers = auth_headers(seeded_workspace.owner_id)
    base = f"/workspaces/{seeded_workspace.id}/repositories"
    response = await client.delete(f"{base}/{first.id}", headers=headers)
    assert response.json() == {"uninstalled": None}
    assert uninstalled == []

    response = await client.delete(f"{base}/{last.id}", headers=headers)
    assert response.json() == {"uninstalled": works}
    assert uninstalled == [42]
    assert await _connected_github_ids(session, seeded_workspace) == set()
    link = await session.scalar(
        select(GitHubInstallation).where(GitHubInstallation.installation_id == 42)
    )
    assert (link is None) == works


@pytest.mark.parametrize(("status_code", "done"), [(204, True), (404, True), (500, False)])
async def test_uninstall_asks_github_to_delete_the_installation(monkeypatch, status_code, done):
    calls: list[str] = []

    async def fake_delete(self, url, **kwargs):
        calls.append(url)
        return httpx.Response(status_code, request=httpx.Request("DELETE", url))

    monkeypatch.setattr("app.services.github_app.app_jwt", lambda: "token")
    monkeypatch.setattr(httpx.AsyncClient, "delete", fake_delete)
    assert await uninstall_app(42) is done
    assert calls[0].endswith("/app/installations/42")
