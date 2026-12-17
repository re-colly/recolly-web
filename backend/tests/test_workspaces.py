from __future__ import annotations

import uuid

from app.models.user import User


async def _create_user(session, email: str | None = None) -> User:
    user = User(email=email or f"outsider-{uuid.uuid4().hex[:10]}@example.com", password_hash="x")
    session.add(user)
    await session.commit()
    return user


async def test_non_member_cannot_read_workspace(client, session, seeded_workspace, auth_headers):
    outsider = await _create_user(session)
    response = await client.get(
        f"/workspaces/{seeded_workspace.id}", headers=auth_headers(outsider.id)
    )
    assert response.status_code == 404


async def test_create_and_list_workspace(client, session, auth_headers):
    user = await _create_user(session)
    created = await client.post(
        "/workspaces", json={"name": "New Team"}, headers=auth_headers(user.id)
    )
    assert created.status_code == 201
    assert created.json()["role"] == "owner"
    listed = await client.get("/workspaces", headers=auth_headers(user.id))
    assert [item["name"] for item in listed.json()] == ["New Team"]


async def test_invite_accept_and_duplicate_membership(
    client, session, seeded_workspace, auth_headers
):
    invite = await client.post(
        f"/workspaces/{seeded_workspace.id}/invites",
        json={"role": "member"},
        headers=auth_headers(seeded_workspace.owner_id),
    )
    assert invite.status_code == 201, invite.text
    token = invite.json()["token"]

    new_user = await _create_user(session)
    accepted = await client.post(f"/invites/{token}/accept", headers=auth_headers(new_user.id))
    assert accepted.status_code == 201
    listed = await client.get("/workspaces", headers=auth_headers(new_user.id))
    assert seeded_workspace.id.__str__() in {item["id"] for item in listed.json()}

    second = await client.post(f"/invites/{token}/accept", headers=auth_headers(new_user.id))
    assert second.status_code == 410


async def test_invite_email_mismatch_is_403(client, session, seeded_workspace, auth_headers):
    invite = await client.post(
        f"/workspaces/{seeded_workspace.id}/invites",
        json={"role": "member", "email": "invited@example.com"},
        headers=auth_headers(seeded_workspace.owner_id),
    )
    new_user = await _create_user(session)
    response = await client.post(
        f"/invites/{invite.json()['token']}/accept", headers=auth_headers(new_user.id)
    )
    assert response.status_code == 403


async def test_member_cannot_promote_self(client, seeded_workspace, auth_headers):
    response = await client.patch(
        f"/workspaces/{seeded_workspace.id}/members/{seeded_workspace.member_id}",
        json={"role": "owner"},
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert response.status_code == 403


async def test_owner_cannot_assign_owner_role(client, seeded_workspace, auth_headers):
    response = await client.patch(
        f"/workspaces/{seeded_workspace.id}/members/{seeded_workspace.member_id}",
        json={"role": "owner"},
        headers=auth_headers(seeded_workspace.owner_id),
    )
    assert response.status_code == 403


async def test_owner_can_promote_member_and_remove_member(client, seeded_workspace, auth_headers):
    promoted = await client.patch(
        f"/workspaces/{seeded_workspace.id}/members/{seeded_workspace.member_id}",
        json={"role": "admin"},
        headers=auth_headers(seeded_workspace.owner_id),
    )
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "admin"

    removed = await client.delete(
        f"/workspaces/{seeded_workspace.id}/members/{seeded_workspace.member_id}",
        headers=auth_headers(seeded_workspace.owner_id),
    )
    assert removed.status_code == 204
    gone = await client.get(
        f"/workspaces/{seeded_workspace.id}",
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert gone.status_code == 404


async def test_last_owner_cannot_be_removed(client, seeded_workspace, auth_headers):
    response = await client.delete(
        f"/workspaces/{seeded_workspace.id}/members/{seeded_workspace.owner_id}",
        headers=auth_headers(seeded_workspace.owner_id),
    )
    assert response.status_code == 409
