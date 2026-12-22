from __future__ import annotations


async def _create_channel(client, workspace_id, headers, name="secret", visibility="restricted"):
    return await client.post(
        f"/workspaces/{workspace_id}/channels",
        json={"name": name, "visibility": visibility},
        headers=headers,
    )


async def test_public_channel_is_listed_for_members(client, seeded_workspace, auth_headers):
    response = await client.get(
        f"/workspaces/{seeded_workspace.id}/channels",
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert response.status_code == 200
    assert str(seeded_workspace.channel_id) in {item["id"] for item in response.json()}


async def test_restricted_channel_is_invisible_until_added(client, seeded_workspace, auth_headers):
    created = await _create_channel(
        client,
        seeded_workspace.id,
        auth_headers(seeded_workspace.owner_id),
    )
    assert created.status_code == 201, created.text
    channel_id = created.json()["id"]

    member_headers = auth_headers(seeded_workspace.member_id)
    listed = await client.get(f"/workspaces/{seeded_workspace.id}/channels", headers=member_headers)
    assert channel_id not in {item["id"] for item in listed.json()}
    assert (await client.get(f"/channels/{channel_id}", headers=member_headers)).status_code == 404

    added = await client.post(
        f"/channels/{channel_id}/members",
        json={"user_id": str(seeded_workspace.member_id)},
        headers=auth_headers(seeded_workspace.owner_id),
    )
    assert added.status_code == 201, added.text
    assert (await client.get(f"/channels/{channel_id}", headers=member_headers)).status_code == 200
    listed = await client.get(f"/workspaces/{seeded_workspace.id}/channels", headers=member_headers)
    assert channel_id in {item["id"] for item in listed.json()}

    removed = await client.delete(
        f"/channels/{channel_id}/members/{seeded_workspace.member_id}",
        headers=auth_headers(seeded_workspace.owner_id),
    )
    assert removed.status_code == 204
    assert (await client.get(f"/channels/{channel_id}", headers=member_headers)).status_code == 404


async def test_member_cannot_create_channel(client, seeded_workspace, auth_headers):
    response = await _create_channel(
        client,
        seeded_workspace.id,
        auth_headers(seeded_workspace.member_id),
        name="nope",
    )
    assert response.status_code == 403


async def test_duplicate_channel_name_is_409(client, seeded_workspace, auth_headers):
    response = await _create_channel(
        client,
        seeded_workspace.id,
        auth_headers(seeded_workspace.owner_id),
        name="general",
        visibility="public",
    )
    assert response.status_code == 409


async def test_archive_is_read_only(client, seeded_workspace, auth_headers):
    created = await _create_channel(
        client,
        seeded_workspace.id,
        auth_headers(seeded_workspace.owner_id),
        name="archive-me",
        visibility="public",
    )
    channel_id = created.json()["id"]
    archived = await client.patch(
        f"/channels/{channel_id}",
        json={"archived": True},
        headers=auth_headers(seeded_workspace.owner_id),
    )
    assert archived.status_code == 200
    assert archived.json()["archived_at"]

    response = await client.post(
        f"/channels/{channel_id}/messages",
        json={"client_id": "archive-1", "body": "too late"},
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert response.status_code == 409
