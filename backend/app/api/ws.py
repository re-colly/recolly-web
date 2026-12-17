from __future__ import annotations

import asyncio
import json
import logging
from uuid import UUID

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.core.db import SessionLocal, set_request_context
from app.core.redis import get_redis
from app.core.security import decode_access_token
from app.models.membership import Membership
from app.models.message import PrivateConversation
from app.models.user import User
from app.services.channels import ChannelError, assert_channel_access, visible_channel_ids
from app.services.events import channel_key, private_key
from app.services.private_chat import PrivateChatError, get_conversation

logger = logging.getLogger(__name__)
router = APIRouter()

CLOSE_UNAUTHORIZED = 4401


async def _load_subscriptions(session, user: User) -> tuple[set[UUID], set[UUID], set[str]]:
    await set_request_context(session, user_id=user.id)
    conversations = await session.execute(
        select(PrivateConversation.id).where(PrivateConversation.user_id == user.id)
    )
    private_ids = set(conversations.scalars().all())

    memberships = await session.execute(
        select(Membership.workspace_id).where(Membership.user_id == user.id)
    )
    workspace_ids = set(memberships.scalars().all())

    channels: set[UUID] = set()
    keys: set[str] = set()
    for workspace_id in workspace_ids:
        ids = await visible_channel_ids(session, workspace_id, user.id)
        channels |= ids
        keys |= {channel_key(workspace_id, channel_id) for channel_id in ids}
    for workspace_id in workspace_ids:
        for conversation_id in private_ids:
            keys.add(private_key(workspace_id, conversation_id))
    return channels, private_ids, keys


async def _can_receive(subscription_key: str, user_id: UUID) -> bool:
    """Re-check visibility at delivery time so stale subscriptions cannot leak events."""
    parts = subscription_key.split(":")
    if len(parts) != 4 or parts[0] != "ws" or parts[2] not in {"ch", "pc"}:
        return False
    try:
        workspace_id = UUID(parts[1])
        scope_id = UUID(parts[3])
    except ValueError:
        return False
    async with SessionLocal() as session:
        try:
            if parts[2] == "ch":
                channel = await assert_channel_access(session, scope_id, user_id)
                return channel.workspace_id == workspace_id
            conversation = await get_conversation(
                session, conversation_id=scope_id, user_id=user_id
            )
            return conversation.workspace_id == workspace_id
        except (ChannelError, PrivateChatError):
            return False
        except Exception:
            logger.exception("failed to re-check websocket subscription")
            return False


async def _forward(pubsub, websocket: WebSocket, user_id: UUID) -> None:
    async for message in pubsub.listen():
        if message.get("type") != "message":
            continue
        subscription_key = message.get("channel")
        if isinstance(subscription_key, bytes):
            subscription_key = subscription_key.decode()
        if not isinstance(subscription_key, str):
            continue
        if not await _can_receive(subscription_key, user_id):
            continue
        await websocket.send_text(message["data"])


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        first = await websocket.receive_json()
    except Exception:
        await websocket.close(code=CLOSE_UNAUTHORIZED)
        return
    if not isinstance(first, dict) or first.get("type") != "auth" or not first.get("token"):
        await websocket.close(code=CLOSE_UNAUTHORIZED)
        return

    try:
        user_id = decode_access_token(str(first["token"]))
    except (jwt.PyJWTError, ValueError):
        await websocket.close(code=CLOSE_UNAUTHORIZED)
        return

    async with SessionLocal() as session:
        user = await session.get(User, user_id)
        if user is None:
            await websocket.close(code=CLOSE_UNAUTHORIZED)
            return
        channels, private_ids, keys = await _load_subscriptions(session, user)

        pubsub = get_redis().pubsub()
        if keys:
            await pubsub.subscribe(*sorted(keys))
        await websocket.send_json(
            {
                "type": "ready",
                "channels": [str(value) for value in channels],
                "private_conversations": [str(value) for value in private_ids],
            }
        )

        forward_task = asyncio.create_task(_forward(pubsub, websocket, user.id))
        try:
            while True:
                frame = await websocket.receive_json()
                if not isinstance(frame, dict):
                    continue
                if frame.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
                elif frame.get("type") == "resubscribe":
                    await pubsub.unsubscribe()
                    channels, private_ids, keys = await _load_subscriptions(session, user)
                    if keys:
                        await pubsub.subscribe(*sorted(keys))
                    await websocket.send_json(
                        {
                            "type": "ready",
                            "channels": [str(value) for value in channels],
                            "private_conversations": [str(value) for value in private_ids],
                        }
                    )
        except WebSocketDisconnect:
            pass
        except json.JSONDecodeError:
            await websocket.close(code=1003)
        finally:
            forward_task.cancel()
            await asyncio.gather(forward_task, return_exceptions=True)
            await pubsub.unsubscribe()
            await pubsub.aclose()
