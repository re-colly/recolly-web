from __future__ import annotations

import uuid

import sqlalchemy as sa

from app.core.db import set_request_context
from app.models.channel import ChannelMember


async def _public_channel(client, workspace, headers, name="ideas"):
    response = await client.post(
        f"/workspaces/{workspace.id}/channels", json={"name": name}, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _listed(client, workspace, headers, channel_id):
    rows = (await client.get(f"/workspaces/{workspace.id}/channels", headers=headers)).json()
    return next((row for row in rows if row["id"] == channel_id), None)


async def test_posting_needs_joining(client, seeded_workspace, auth_headers):
    owner = auth_headers(seeded_workspace.owner_id)
    member = auth_headers(seeded_workspace.member_id)
    channel = await _public_channel(client, seeded_workspace, owner)
    assert channel["is_member"] is True and channel["member_count"] == 1
    url = f"/channels/{channel['id']}"

    listed = await _listed(client, seeded_workspace, member, channel["id"])
    assert listed["is_member"] is False
    assert (await client.get(f"{url}/messages", headers=member)).status_code == 200
    refused = await client.post(f"{url}/messages", json={"body": "hi"}, headers=member)
    assert refused.status_code == 403

    for _ in range(2):  # joining twice is harmless
        joined = await client.post(f"{url}/join", headers=member)
        assert joined.status_code == 200, joined.text
        assert joined.json()["is_member"] is True and joined.json()["member_count"] == 2
    posted = await client.post(f"{url}/messages", json={"body": "hi"}, headers=member)
    assert posted.status_code == 201

    left = await client.post(f"{url}/leave", headers=member)
    assert left.json()["is_member"] is False and left.json()["member_count"] == 1
    refused = await client.post(f"{url}/messages", json={"body": "hi"}, headers=member)
    assert refused.status_code == 403


async def test_restricted_channel_cannot_be_joined_or_orphaned(
    client, seeded_workspace, auth_headers
):
    owner = auth_headers(seeded_workspace.owner_id)
    member = auth_headers(seeded_workspace.member_id)
    channel = (
        await client.post(
            f"/workspaces/{seeded_workspace.id}/channels",
            json={"name": "secret", "visibility": "restricted"},
            headers=owner,
        )
    ).json()
    url = f"/channels/{channel['id']}"
    assert (await client.post(f"{url}/join", headers=member)).status_code == 404
    assert (await client.post(f"{url}/leave", headers=owner)).status_code == 409

    await client.post(
        f"{url}/members", json={"user_id": str(seeded_workspace.member_id)}, headers=owner
    )
    assert (await client.post(f"{url}/leave", headers=member)).status_code == 200
    assert (await client.get(url, headers=member)).status_code == 404


async def test_other_workspaces_cannot_join(client, seeded_two_workspaces, auth_headers):
    first, second = seeded_two_workspaces
    response = await client.post(
        f"/channels/{first.channel_id}/join", headers=auth_headers(second.owner_id)
    )
    assert response.status_code == 404


async def test_restricting_a_channel_keeps_the_admin_in(client, seeded_workspace, auth_headers):
    owner = auth_headers(seeded_workspace.owner_id)
    channel = await _public_channel(client, seeded_workspace, owner)
    url = f"/channels/{channel['id']}"
    await client.post(f"{url}/leave", headers=owner)
    changed = await client.patch(url, json={"visibility": "restricted"}, headers=owner)
    assert changed.json()["is_member"] is True
    assert (await client.get(url, headers=owner)).status_code == 200


async def test_invited_person_starts_in_first_channel_and_leaves_with_workspace(
    client, session, seeded_workspace, auth_headers, unique_email
):
    owner = auth_headers(seeded_workspace.owner_id)
    await _public_channel(client, seeded_workspace, owner)
    invite = (
        await client.post(
            f"/workspaces/{seeded_workspace.id}/invites", json={"role": "member"}, headers=owner
        )
    ).json()
    signup = (
        await client.post("/auth/signup", json={"email": unique_email, "password": "long-password"})
    ).json()
    user_id = uuid.UUID(signup["user"]["id"])
    headers = auth_headers(user_id)
    accepted = await client.post(f"/invites/{invite['token']}/accept", headers=headers)
    assert accepted.status_code == 201, accepted.text
    rows = (await client.get(f"/workspaces/{seeded_workspace.id}/channels", headers=headers)).json()
    assert {row["name"]: row["is_member"] for row in rows} == {"general": True, "ideas": False}

    removed = await client.delete(
        f"/workspaces/{seeded_workspace.id}/members/{user_id}", headers=owner
    )
    assert removed.status_code == 204
    await set_request_context(session, workspace_id=seeded_workspace.id)
    left = await session.scalar(
        sa.select(sa.func.count())
        .select_from(ChannelMember)
        .where(ChannelMember.user_id == user_id)
    )
    assert left == 0
