"""Behaviour the web app relies on: names, newest-first history, live updates and jobs."""

from __future__ import annotations

import uuid

import respx
from httpx import Response
from redis import Redis
from starlette.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services.memory import search_memory
from app.workers.queue import enqueue_agent_job


async def test_signup_keeps_display_name(client, unique_email):
    response = await client.post(
        "/auth/signup",
        json={"email": unique_email, "password": "long-password", "display_name": " Ada "},
    )
    assert response.status_code == 201, response.text
    assert response.json()["user"]["display_name"] == "Ada"


async def test_members_include_profile(client, seeded_workspace, auth_headers):
    response = await client.get(
        f"/workspaces/{seeded_workspace.id}/members",
        headers=auth_headers(seeded_workspace.owner_id),
    )
    member = response.json()[0]
    assert member["joined_at"]
    assert "display_name" in member and "github_login" in member


async def test_github_start_can_redirect(client):
    response = await client.get("/auth/github?redirect=true")
    assert response.status_code == 303
    assert response.headers["location"].startswith("https://github.com/login/oauth/authorize")
    assert "github_oauth_state" in response.headers["set-cookie"]


async def test_history_pages_back_from_newest(client, seeded_workspace, auth_headers):
    headers = auth_headers(seeded_workspace.owner_id)
    url = f"/channels/{seeded_workspace.channel_id}/messages"
    for number in range(5):
        await client.post(url, json={"body": f"m{number}"}, headers=headers)

    newest = (await client.get(f"{url}?latest=true&limit=2", headers=headers)).json()
    assert [message["body"] for message in newest] == ["m3", "m4"]
    older = (await client.get(f"{url}?before={newest[0]['id']}&limit=2", headers=headers)).json()
    assert [message["body"] for message in older] == ["m1", "m2"]
    missing = await client.get(f"{url}?before={uuid.uuid4()}", headers=headers)
    assert missing.status_code == 404


async def test_new_user_gets_live_updates_after_resubscribe(unique_email):
    from app.core.db import engine

    await engine.dispose()
    with TestClient(app) as client:
        signup = client.post(
            "/auth/signup", json={"email": unique_email, "password": "long-password"}
        ).json()
        headers = {"Authorization": f"Bearer {signup['access_token']}"}
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json({"type": "auth", "token": signup["access_token"]})
            assert websocket.receive_json()["channels"] == []

            workspace = client.post("/workspaces", json={"name": "New"}, headers=headers).json()
            channel = client.post(
                f"/workspaces/{workspace['id']}/channels", json={"name": "general"}, headers=headers
            ).json()
            websocket.send_json({"type": "resubscribe"})
            assert websocket.receive_json()["channels"] == [channel["id"]]
            client.post(f"/channels/{channel['id']}/messages", json={"body": "hi"}, headers=headers)
            assert websocket.receive_json()["message"]["body"] == "hi"


async def test_agent_job_reaches_the_worker_queue(monkeypatch):
    monkeypatch.setattr(get_settings(), "run_jobs_inline", False)
    await enqueue_agent_job(
        workspace_id=uuid.uuid4(),
        scope_type="channel",
        scope_id=uuid.uuid4(),
        message_id=uuid.uuid4(),
        asker_id=uuid.uuid4(),
    )
    with Redis.from_url(get_settings().redis_url) as connection:
        assert connection.llen("rq:queue:default") == 1


@respx.mock
async def test_search_survives_embedding_failure(client, session, seeded_workspace, auth_headers):
    base = get_settings().gemini_base_url
    respx.get(f"{base}/models").mock(return_value=Response(200, json={}))
    embed = respx.post(url__startswith=f"{base}/models/").mock(return_value=Response(429))
    added = await client.post(
        "/me/keys",
        json={"provider": "gemini", "key": "test-key-1234", "tier": "free"},
        headers=auth_headers(seeded_workspace.owner_id),
    )
    assert added.status_code == 201, added.text
    hits = await search_memory(
        session,
        workspace_id=seeded_workspace.id,
        user_id=seeded_workspace.owner_id,
        query="anything",
    )
    assert embed.called
    assert hits == []


async def test_share_preview_is_redacted_and_private(client, seeded_workspace, auth_headers):
    owner = auth_headers(seeded_workspace.owner_id)
    conversation = (
        await client.post(
            f"/workspaces/{seeded_workspace.id}/private-conversations", json={}, headers=owner
        )
    ).json()
    base = f"/private-conversations/{conversation['id']}"
    secret = "ghp_" + "a" * 36
    message = (
        await client.post(f"{base}/messages", json={"body": f"use {secret}"}, headers=owner)
    ).json()
    payload = {"message_ids": [message["id"]]}
    preview = await client.post(f"{base}/share/preview", json=payload, headers=owner)
    assert preview.status_code == 200, preview.text
    assert preview.json()[0]["redactions"] == 1
    assert secret not in preview.json()[0]["body"]

    member = auth_headers(seeded_workspace.member_id)
    denied = await client.post(f"{base}/share/preview", json=payload, headers=member)
    assert denied.status_code == 404
