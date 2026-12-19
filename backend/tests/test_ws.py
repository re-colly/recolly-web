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


async def test_typing_event_is_broadcast_to_channel(seeded_workspace):
    from app.core.db import engine

    await engine.dispose()
    token = create_access_token(seeded_workspace.member_id)
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json({"type": "auth", "token": token})
            ready = websocket.receive_json()
            assert ready["type"] == "ready"
            websocket.send_json(
                {
                    "type": "typing",
                    "channel_id": str(seeded_workspace.channel_id),
                    "typing": True,
                }
            )
            event = websocket.receive_json()
            assert event["type"] == "typing"
            assert event["scope_type"] == "channel"
            assert event["scope_id"] == str(seeded_workspace.channel_id)
            assert event["channel_id"] == str(seeded_workspace.channel_id)
            assert event["user_id"] == str(seeded_workspace.member_id)
            assert event["typing"] is True


async def test_ws_read_ack_marks_channel_read(client, seeded_workspace, auth_headers):
    message = await client.post(
        f"/channels/{seeded_workspace.channel_id}/messages",
        json={"client_id": "read-ack-msg", "body": "needs ack"},
        headers=auth_headers(seeded_workspace.member_id),
    )
    assert message.status_code == 201, message.text
    from app.core.db import engine
    from app.core.redis import close_redis

    await engine.dispose()
    await close_redis()
    token = create_access_token(seeded_workspace.owner_id)
    with TestClient(app) as test_client:
        with test_client.websocket_connect("/ws") as websocket:
            websocket.send_json({"type": "auth", "token": token})
            ready = websocket.receive_json()
            assert ready["type"] == "ready"
            websocket.send_json(
                {
                    "type": "read.ack",
                    "channel_id": str(seeded_workspace.channel_id),
                    "last_read_id": message.json()["id"],
                }
            )
            event = websocket.receive_json()
            assert event["type"] == "read.ack"
            assert event["channel_id"] == str(seeded_workspace.channel_id)
            assert event["user_id"] == str(seeded_workspace.owner_id)
            assert event["last_read_message_id"] == message.json()["id"]

    await engine.dispose()
    unread = await client.get(
        f"/channels/{seeded_workspace.channel_id}/unread",
        headers=auth_headers(seeded_workspace.owner_id),
    )
    assert unread.status_code == 200
    assert unread.json()["unread_count"] == 0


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
