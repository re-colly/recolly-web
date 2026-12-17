from __future__ import annotations

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.security import create_access_token
from app.main import app


def test_ws_rejects_invalid_token():
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json({"type": "auth", "token": "not-a-token"})
            with pytest.raises(WebSocketDisconnect) as exc:
                websocket.receive_json()
            assert exc.value.code == 4401


async def test_message_reaches_subscriber(seeded_workspace):
    from app.core.db import engine

    await engine.dispose()
    token = create_access_token(seeded_workspace.member_id)
    headers = {"Authorization": f"Bearer {token}"}

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json({"type": "auth", "token": token})
            ready = websocket.receive_json()
            assert ready["type"] == "ready"
            assert str(seeded_workspace.channel_id) in ready["channels"]

            response = client.post(
                f"/channels/{seeded_workspace.channel_id}/messages",
                json={"client_id": "ws-1", "body": "hi over realtime"},
                headers=headers,
            )
            assert response.status_code == 201, response.text
            event = websocket.receive_json()
            assert event["type"] == "message.created"
            assert event["message"]["body"] == "hi over realtime"


async def test_removed_channel_member_stops_receiving_restricted_messages(
    client, seeded_workspace, auth_headers
):
    owner_headers = auth_headers(seeded_workspace.owner_id)
    created = await client.post(
        f"/workspaces/{seeded_workspace.id}/channels",
        json={"name": "stale-room", "visibility": "restricted"},
        headers=owner_headers,
    )
    assert created.status_code == 201, created.text
    restricted_id = created.json()["id"]
    added = await client.post(
        f"/channels/{restricted_id}/members",
        json={"user_id": str(seeded_workspace.member_id)},
        headers=owner_headers,
    )
    assert added.status_code == 201, added.text

    from app.core.db import engine

    await engine.dispose()
    member_token = create_access_token(seeded_workspace.member_id)
    with TestClient(app) as test_client:
        with test_client.websocket_connect("/ws") as websocket:
            websocket.send_json({"type": "auth", "token": member_token})
            ready = websocket.receive_json()
            assert restricted_id in ready["channels"]

            removed = test_client.delete(
                f"/channels/{restricted_id}/members/{seeded_workspace.member_id}",
                headers=owner_headers,
            )
            assert removed.status_code == 204, removed.text

            restricted = test_client.post(
                f"/channels/{restricted_id}/messages",
                json={"client_id": "stale-restricted", "body": "must not leak"},
                headers=owner_headers,
            )
            assert restricted.status_code == 201, restricted.text
            visible = test_client.post(
                f"/channels/{seeded_workspace.channel_id}/messages",
                json={"client_id": "still-visible", "body": "visible after removal"},
                headers=owner_headers,
            )
            assert visible.status_code == 201, visible.text

            event = websocket.receive_json()
            assert event["type"] == "message.created"
            assert event["message"]["body"] == "visible after removal"
            assert event["message"]["channel_id"] == str(seeded_workspace.channel_id)


async def test_restricted_channel_is_not_subscribed(client, seeded_workspace, auth_headers):
    created = await client.post(
        f"/workspaces/{seeded_workspace.id}/channels",
        json={"name": "secret-room", "visibility": "restricted"},
        headers=auth_headers(seeded_workspace.owner_id),
    )
    channel_id = created.json()["id"]
    from app.core.db import engine

    await engine.dispose()
    token = create_access_token(seeded_workspace.member_id)
    with TestClient(app) as test_client:
        with test_client.websocket_connect("/ws") as websocket:
            websocket.send_json({"type": "auth", "token": token})
            ready = websocket.receive_json()
            assert channel_id not in ready["channels"]
