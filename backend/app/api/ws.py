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
from app.services.events import channel_key, private_key, publish_event
from app.services.messages import MessageError
from app.services.private_chat import PrivateChatError, get_conversation
from app.services.reads import mark_channel_read

logger = logging.getLogger(__name__)
router = APIRouter()

CLOSE_UNAUTHORIZED = 4401


async def _load_subscriptions(
    session, user_id: UUID
) -> tuple[set[UUID], set[UUID], set[str]]:
    await set_request_context(session, user_id=user_id)
    conversations = await session.execute(
        select(PrivateConversation.id).where(PrivateConversation.user_id == user_id)
    )
    private_ids = set(conversations.scalars().all())

    memberships = await session.execute(
        select(Membership.workspace_id).where(Membership.user_id == user_id)
    )
    workspace_ids = set(memberships.scalars().all())

    channels: set[UUID] = set()
    keys: set[str] = set()
    for workspace_id in workspace_ids:
        ids = await visible_channel_ids(session, workspace_id, user_id)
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
        channels, private_ids, keys = await _load_subscriptions(session, user_id)

        pubsub = get_redis().pubsub()
        # Always hold one subscription: listen() stops as soon as there are none,
        # which would leave people who have no workspace yet without live updates.
        await pubsub.subscribe(f"ws:user:{user_id}", *sorted(keys))
        # End the transaction so an idle socket does not hold a database connection.
        await session.commit()
        await websocket.send_json(
            {
                "type": "ready",
                "channels": [str(value) for value in channels],
                "private_conversations": [str(value) for value in private_ids],
            }
        )

        forward_task = asyncio.create_task(_forward(pubsub, websocket, user_id))
        try:
            while True:
                frame = await websocket.receive_json()
                if not isinstance(frame, dict):
                    continue
                if frame.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
                elif frame.get("type") == "typing":
                    scope_type = frame.get("scope_type")
                    scope_id_raw = frame.get("scope_id")
                    if frame.get("channel_id"):
                        scope_type = "channel"
                        scope_id_raw = frame.get("channel_id")
                    elif frame.get("conversation_id"):
                        scope_type = "private"
                        scope_id_raw = frame.get("conversation_id")
                    try:
                        scope_id = UUID(str(scope_id_raw))
                    except (TypeError, ValueError):
                        continue
                    typing = bool(frame.get("typing", True))
                    try:
                        if scope_type == "channel":
                            channel = await assert_channel_access(session, scope_id, user_id)
                            key = channel_key(channel.workspace_id, channel.id)
                            workspace_id = channel.workspace_id
                        elif scope_type == "private":
                            conversation = await get_conversation(
                                session, conversation_id=scope_id, user_id=user_id
                            )
                            key = private_key(conversation.workspace_id, conversation.id)
                            workspace_id = conversation.workspace_id
                        else:
                            continue
                        event = {
                            "type": "typing",
                            "scope_type": scope_type,
                            "scope_id": str(scope_id),
                            "workspace_id": str(workspace_id),
                            "user_id": str(user_id),
                            "typing": typing,
                        }
                        if scope_type == "channel":
                            event["channel_id"] = str(scope_id)
                        await get_redis().publish(key, json.dumps(event))
                    except (ChannelError, PrivateChatError, ValueError):
                        continue
                    finally:
                        await session.rollback()
                elif frame.get("type") == "read.ack":
                    channel_id_raw = frame.get("channel_id") or frame.get("scope_id")
                    message_id_raw = (
                        frame.get("last_read_id")
                        or frame.get("message_id")
                        or frame.get("last_read_message_id")
                    )
                    try:
                        channel_id = UUID(str(channel_id_raw))
                        message_id = UUID(str(message_id_raw))
                        read = await mark_channel_read(
                            session,
                            channel_id=channel_id,
                            message_id=message_id,
                            user_id=user_id,
                        )
                        read_workspace_id = read.workspace_id
                        read_message_id = read.last_read_message_id
                        await session.commit()
                        await publish_event(
                            read_workspace_id,
                            "channel",
                            channel_id,
                            {
                                "type": "read.ack",
                                "channel_id": str(channel_id),
                                "user_id": str(user_id),
                                "last_read_message_id": str(read_message_id),
                            },
                        )
                    except (ChannelError, MessageError, ValueError):
                        await session.rollback()
                        continue
                elif frame.get("type") == "resubscribe":
                    previous = keys
                    channels, private_ids, keys = await _load_subscriptions(session, user_id)
                    if keys - previous:
                        await pubsub.subscribe(*sorted(keys - previous))
                    if previous - keys:
                        await pubsub.unsubscribe(*sorted(previous - keys))
                    await session.commit()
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
