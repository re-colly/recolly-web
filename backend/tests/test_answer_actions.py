"""Retrying and rating agent answers, whose key was used, and linking GitHub."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import pytest

from app.core.db import SessionLocal, set_request_context
from app.models.message import Message
from app.models.provider_key import ProviderKey
from app.models.user import User
from app.services.agent import AgentJob, run_agent_job
from app.services.key_vault import encrypt_key
from app.services.providers.base import TextDelta


async def _answer(session, workspace, *, status: str, with_question: bool = True) -> Message:
    await set_request_context(session, user_id=workspace.member_id, workspace_id=workspace.id)
    common = {
        "workspace_id": workspace.id,
        "channel_id": workspace.channel_id,
        "author_id": workspace.member_id,
        "citations": [],
    }
    question = Message(**common, author_type="user", body="@agent why?", status="complete")
    session.add(question)
    await session.flush()
    answer = Message(
        **common,
        author_type="agent",
        body="partial",
        status=status,
        trigger_message_id=question.id if with_question else None,
    )
    session.add(answer)
    await session.commit()
    return answer


@pytest.fixture
def jobs(monkeypatch):
    queued: list[dict] = []

    async def fake_enqueue(**kwargs):
        queued.append(kwargs)

    monkeypatch.setattr("app.api.routes.messages.enqueue_agent_job", fake_enqueue)
    return queued


async def test_retry_refills_the_same_answer(
    client, session, seeded_workspace, auth_headers, jobs, monkeypatch
):
    answer = await _answer(session, seeded_workspace, status="failed")
    owner = auth_headers(seeded_workspace.owner_id)
    response = await client.post(f"/messages/{answer.id}/retry", headers=owner)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "streaming" and response.json()["body"] == ""
    # A second click must not start a second answer.
    again = await client.post(f"/messages/{answer.id}/retry", headers=owner)
    assert again.status_code == 409
    assert len(jobs) == 1
    assert jobs[0]["asker_id"] == seeded_workspace.owner_id

    await set_request_context(
        session, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
    )
    encrypted = encrypt_key("test-key-1234")
    session.add(
        ProviderKey(
            workspace_id=seeded_workspace.id,
            owner_type="workspace",
            owner_id=seeded_workspace.owner_id,
            provider="groq",
            tier="free",
            ciphertext=encrypted.ciphertext,
            key_version=encrypted.key_version,
            last4="1234",
        )
    )
    await session.commit()

    async def generate(self, messages, *, stream=True):
        yield TextDelta(text="Because.", provider="groq")

    monkeypatch.setattr("app.services.providers.groq.GroqProvider.generate", generate)
    await run_agent_job(AgentJob(**jobs[0]))

    async with SessionLocal() as check:
        await set_request_context(
            check, user_id=seeded_workspace.owner_id, workspace_id=seeded_workspace.id
        )
        saved = await check.get(Message, answer.id)
        assert (saved.status, saved.body) == ("complete", "Because.")
        assert saved.key_used == {"owner": "workspace", "provider": "groq"}


async def test_retry_refuses_finished_or_unknown_questions(
    client, session, seeded_workspace, auth_headers, jobs
):
    headers = auth_headers(seeded_workspace.member_id)
    done = await _answer(session, seeded_workspace, status="complete")
    orphan = await _answer(session, seeded_workspace, status="failed", with_question=False)
    assert (await client.post(f"/messages/{done.id}/retry", headers=headers)).status_code == 409
    assert (await client.post(f"/messages/{orphan.id}/retry", headers=headers)).status_code == 409
    assert jobs == []


async def test_rating_is_per_person(client, session, seeded_workspace, auth_headers):
    answer = await _answer(session, seeded_workspace, status="complete")
    member = auth_headers(seeded_workspace.member_id)
    owner = auth_headers(seeded_workspace.owner_id)
    url = f"/messages/{answer.id}/feedback"
    history = f"/channels/{seeded_workspace.channel_id}/messages"

    async def mine(headers):
        rows = (await client.get(history, headers=headers)).json()
        return next(row for row in rows if row["id"] == str(answer.id))["my_feedback"]

    for rating in ("up", "down"):
        saved = await client.put(url, json={"rating": rating}, headers=member)
        assert saved.status_code == 200, saved.text
        assert saved.json()["my_feedback"] == rating
    assert await mine(member) == "down"
    assert await mine(owner) is None
    await client.put(url, json={"rating": None}, headers=member)
    assert await mine(member) is None
    assert (await client.put(url, json={"rating": "meh"}, headers=member)).status_code == 422


@pytest.mark.permissions
async def test_other_workspaces_cannot_retry_or_rate(
    client, session, seeded_two_workspaces, auth_headers, jobs
):
    first, second = seeded_two_workspaces
    failed = await _answer(session, first, status="failed")
    done = await _answer(session, first, status="complete")
    outsider = auth_headers(second.owner_id)
    retried = await client.post(f"/messages/{failed.id}/retry", headers=outsider)
    rated = await client.put(
        f"/messages/{done.id}/feedback", json={"rating": "up"}, headers=outsider
    )
    assert (retried.status_code, rated.status_code) == (404, 404)
    assert jobs == []


async def test_members_see_shared_keys_without_details(
    client, seeded_workspace, auth_headers, monkeypatch
):
    async def valid(provider: str, plaintext: str) -> bool:
        return True

    monkeypatch.setattr("app.api.routes.workspace_keys.validate_key", valid)
    url = f"/workspaces/{seeded_workspace.id}/keys"
    await client.post(
        url,
        json={"provider": "groq", "key": "gsk_1234567890", "tier": "free"},
        headers=auth_headers(seeded_workspace.owner_id),
    )
    shared = await client.get(f"{url}/shared", headers=auth_headers(seeded_workspace.member_id))
    assert shared.json() == [{"provider": "groq", "tier": "free"}]


@pytest.mark.parametrize("taken", [False, True])
async def test_link_github_to_signed_in_account(
    client, session, seeded_workspace, auth_headers, monkeypatch, taken
):
    if taken:
        session.add(User(email="other@example.com", github_user_id="77"))
        await session.commit()

    async def fake_exchange(code: str) -> str:
        return "token"

    async def fake_user(token: str) -> dict:
        return {"id": 77, "login": "octo", "email": None}

    monkeypatch.setattr("app.api.routes.auth.exchange_code", fake_exchange)
    monkeypatch.setattr("app.api.routes.auth.fetch_github_user", fake_user)
    assert (await client.post("/auth/github/link")).status_code == 401

    headers = auth_headers(seeded_workspace.member_id)
    started = await client.post("/auth/github/link", headers=headers)
    state = parse_qs(urlparse(started.json()["url"]).query)["state"][0]
    done = await client.get(f"/auth/github/callback?code=x&state={state}")
    assert done.status_code == 303, done.text
    outcome = "taken" if taken else "linked"
    assert done.headers["location"].endswith(f"/settings/account?github={outcome}")
    me = (await client.get("/auth/me", headers=headers)).json()
    assert me["github_login"] == (None if taken else "octo")
