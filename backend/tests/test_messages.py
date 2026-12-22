from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models.user import User


async def _outsider(session):
    user = User(email=f"outsider-{uuid.uuid4().hex[:8]}@example.com", password_hash="x")
    session.add(user)
    await session.commit()
    return user


async def test_same_client_id_creates_one_message(client, seeded_workspace, auth_headers):
    body = {
        "client_id": "3f1c9e2a-6f1f-4a8e-9a0e-1f2c3d4e5f60",
        "body": "hello",
    }
    headers = auth_headers(seeded_workspace.member_id)
    first = await client.post(
        f"/channels/{seeded_workspace.channel_id}/messages", json=body, headers=headers
    )
    second = await client.post(
        f"/channels/{seeded_workspace.channel_id}/messages", json=body, headers=headers
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]


async def test_github_token_is_redacted_before_storage(client, seeded_workspace, auth_headers):
    raw = "token ghp_" + "a" * 36
    response = await client.post(
        f"/channels/{seeded_workspace.channel_id}/messages",
        json={"client_id": "c1", "body": raw},
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert response.status_code == 201
    assert "ghp_" not in response.json()["body"]
    assert "[REDACTED:github_token]" in response.json()["body"]


async def test_history_cursor_and_soft_delete(client, seeded_workspace, auth_headers):
    headers = auth_headers(seeded_workspace.member_id)
    created = []
    for index in range(3):
        response = await client.post(
            f"/channels/{seeded_workspace.channel_id}/messages",
            json={"client_id": f"m-{index}", "body": f"message {index}"},
            headers=headers,
        )
        assert response.status_code == 201
        created.append(response.json())

    first_page = await client.get(
        f"/channels/{seeded_workspace.channel_id}/messages?limit=2", headers=headers
    )
    assert [item["body"] for item in first_page.json()] == ["message 0", "message 1"]

    second_page = await client.get(
        f"/channels/{seeded_workspace.channel_id}/messages?after={created[1]['id']}",
        headers=headers,
    )
    assert [item["body"] for item in second_page.json()] == ["message 2"]

    deleted = await client.delete(f"/messages/{created[0]['id']}", headers=headers)
    assert deleted.status_code == 204
    after = await client.get(f"/channels/{seeded_workspace.channel_id}/messages", headers=headers)
    assert created[0]["id"] not in {item["id"] for item in after.json()}


async def test_only_author_can_edit_or_delete(client, session, seeded_workspace, auth_headers):
    headers = auth_headers(seeded_workspace.member_id)
    response = await client.post(
        f"/channels/{seeded_workspace.channel_id}/messages",
        json={"client_id": "auth-1", "body": "mine"},
        headers=headers,
    )
    message_id = response.json()["id"]

    outsider = await _outsider(session)
    assert (
        await client.patch(
            f"/messages/{message_id}",
            json={"body": "hijacked"},
            headers=auth_headers(outsider.id),
        )
    ).status_code == 404
    assert (
        await client.delete(
            f"/messages/{message_id}", headers=auth_headers(seeded_workspace.owner_id)
        )
    ).status_code == 404

    edited = await client.patch(f"/messages/{message_id}", json={"body": "edited"}, headers=headers)
    assert edited.status_code == 200
    assert edited.json()["body"] == "edited"
    assert edited.json()["edited_at"]


@pytest.mark.permissions
async def test_cross_workspace_channel_write_is_404(client, seeded_two_workspaces, auth_headers):
    first, second = seeded_two_workspaces
    response = await client.post(
        f"/channels/{second.channel_id}/messages",
        json={"client_id": "cross-1", "body": "should not land"},
        headers=auth_headers(first.member_id),
    )
    assert response.status_code == 404


async def test_thread_replies_are_stored_and_filterable(client, seeded_workspace, auth_headers):
    headers = auth_headers(seeded_workspace.member_id)
    root = await client.post(
        f"/channels/{seeded_workspace.channel_id}/messages",
        json={"client_id": "thread-root", "body": "start a thread"},
        headers=headers,
    )
    assert root.status_code == 201, root.text
    root_id = root.json()["id"]
    assert root.json()["thread_root_id"] is None

    reply = await client.post(
        f"/channels/{seeded_workspace.channel_id}/messages",
        json={
            "client_id": "thread-reply",
            "body": "first reply",
            "thread_root_id": root_id,
        },
        headers=headers,
    )
    assert reply.status_code == 201, reply.text
    assert reply.json()["thread_root_id"] == root_id

    nested = await client.post(
        f"/channels/{seeded_workspace.channel_id}/messages",
        json={
            "client_id": "thread-nested",
            "body": "reply to a reply",
            "thread_root_id": reply.json()["id"],
        },
        headers=headers,
    )
    assert nested.status_code == 201, nested.text
    assert nested.json()["thread_root_id"] == root_id

    listed = await client.get(
        f"/channels/{seeded_workspace.channel_id}/messages?thread_root_id={root_id}",
        headers=headers,
    )
    assert listed.status_code == 200
    assert [item["body"] for item in listed.json()] == ["first reply", "reply to a reply"]

    missing = await client.post(
        f"/channels/{seeded_workspace.channel_id}/messages",
        json={
            "client_id": "thread-missing",
            "body": "nope",
            "thread_root_id": str(uuid.uuid4()),
        },
        headers=headers,
    )
    assert missing.status_code == 404


async def test_redacted_message_row_contains_no_secret(
    client, session, seeded_workspace, auth_headers
):
    from app.core.db import set_request_context
    from app.models.message import Message

    secret = "AIza" + "b" * 35
    await client.post(
        f"/channels/{seeded_workspace.channel_id}/messages",
        json={"client_id": "row-1", "body": secret},
        headers=auth_headers(seeded_workspace.member_id),
    )
    await set_request_context(
        session, user_id=seeded_workspace.member_id, workspace_id=seeded_workspace.id
    )
    row = await session.scalar(select(Message))
    assert row is not None
    assert "AIza" not in row.body
