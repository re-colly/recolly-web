from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict
from uuid import UUID

import httpx
from sqlalchemy import select

from app.core.db import SessionLocal, engine, set_request_context
from app.core.metrics import increment
from app.models.message import Message
from app.models.repository import RepositoryWorkspace
from app.models.usage import UsageRecord
from app.services.channels import ChannelError
from app.services.events import publish_event
from app.services.pr_review import finalize_review, review_pr
from app.services.providers.base import NoProviderKeyError, ProviderError

logger = logging.getLogger(__name__)


def _event(message: Message) -> dict:
    return {
        "id": str(message.id),
        "workspace_id": str(message.workspace_id),
        "channel_id": str(message.channel_id),
        "thread_root_id": str(message.thread_root_id) if message.thread_root_id else None,
        "author_id": str(message.author_id),
        "author_type": message.author_type,
        "client_id": message.client_id,
        "body": message.body,
        "citations": message.citations,
        "status": message.status,
        "edited_at": message.edited_at,
        "deleted_at": message.deleted_at,
        "created_at": message.created_at,
    }


async def _fail(
    session,
    *,
    workspace_id: UUID,
    channel_id: UUID,
    message_id: UUID,
    asker_id: UUID,
    reason: str,
    detail: str,
    partial: str = "",
) -> None:
    try:
        await session.rollback()
        await set_request_context(session, user_id=asker_id, workspace_id=workspace_id)
        message = await session.scalar(
            select(Message).where(
                Message.id == message_id,
                Message.workspace_id == workspace_id,
                Message.channel_id == channel_id,
            )
        )
        if message is None:
            return
        message.body = partial
        message.status = "failed"
        await session.commit()
        increment("agent_failures_total", reason=reason)
        await publish_event(
            workspace_id,
            "channel",
            channel_id,
            {
                "type": "agent.error",
                "message_id": str(message.id),
                "reason": reason,
                "detail": detail,
            },
        )
    except Exception:
        logger.exception("failed to persist PR review error message_id=%s", message_id)


async def run_pr_review_job(
    repository_id: UUID,
    pr_number: int,
    asker_id: UUID,
    channel_id: UUID,
    message_id: UUID,
) -> None:
    async with SessionLocal() as session:
        message: Message | None = None
        workspace_id: UUID | None = None
        parts: list[str] = []
        try:
            mapping = await session.scalar(
                select(RepositoryWorkspace).where(
                    RepositoryWorkspace.repository_id == repository_id
                )
            )
            if mapping is None:
                logger.warning("PR review repository %s not found", repository_id)
                return
            workspace_id = mapping.workspace_id
            await set_request_context(session, user_id=asker_id, workspace_id=workspace_id)
            message = await session.scalar(
                select(Message).where(
                    Message.id == message_id,
                    Message.workspace_id == workspace_id,
                    Message.channel_id == channel_id,
                )
            )
            if message is None:
                logger.warning("PR review message %s not found", message_id)
                return

            sink: dict = {}
            provider_name = "gemini"
            async for delta in review_pr(repository_id, pr_number, asker_id, channel_id, sink=sink):
                parts.append(delta.text)
                provider_name = delta.provider
                await publish_event(
                    workspace_id,
                    "channel",
                    channel_id,
                    {
                        "type": "message.delta",
                        "message_id": str(message.id),
                        "delta": delta.text,
                    },
                )

            cleaned, citations = finalize_review("".join(parts), sink.get("hits", []))
            message.body = cleaned
            message.status = "complete"
            message.citations = [asdict(citation) for citation in citations]
            session.add(
                UsageRecord(
                    workspace_id=workspace_id,
                    user_id=asker_id,
                    provider=provider_name,
                    request_type="pr_review",
                    input_tokens=sink.get("prompt_chars", 0) // 4,
                    output_tokens=len(cleaned) // 4,
                )
            )
            await session.commit()
            await publish_event(
                workspace_id,
                "channel",
                channel_id,
                {"type": "message.completed", "message": _event(message)},
            )
        except NoProviderKeyError as exc:
            if message is not None and workspace_id is not None:
                await _fail(
                    session,
                    workspace_id=workspace_id,
                    channel_id=channel_id,
                    message_id=message.id,
                    asker_id=asker_id,
                    reason="no_key",
                    detail=str(exc),
                    partial="".join(parts),
                )
        except ProviderError as exc:
            if message is not None and workspace_id is not None:
                await _fail(
                    session,
                    workspace_id=workspace_id,
                    channel_id=channel_id,
                    message_id=message.id,
                    asker_id=asker_id,
                    reason=exc.kind,
                    detail=str(exc),
                    partial="".join(parts),
                )
        except (ChannelError, LookupError) as exc:
            if message is not None and workspace_id is not None:
                await _fail(
                    session,
                    workspace_id=workspace_id,
                    channel_id=channel_id,
                    message_id=message.id,
                    asker_id=asker_id,
                    reason="not_found",
                    detail=str(exc),
                    partial="".join(parts),
                )
        except httpx.HTTPError:
            if message is not None and workspace_id is not None:
                await _fail(
                    session,
                    workspace_id=workspace_id,
                    channel_id=channel_id,
                    message_id=message.id,
                    asker_id=asker_id,
                    reason="github_error",
                    detail="GitHub request failed",
                    partial="".join(parts),
                )
        except Exception:
            logger.exception("PR review job failed message_id=%s", message_id)
            if message is not None and workspace_id is not None:
                await _fail(
                    session,
                    workspace_id=workspace_id,
                    channel_id=channel_id,
                    message_id=message.id,
                    asker_id=asker_id,
                    reason="fatal",
                    detail="The PR review failed unexpectedly.",
                    partial="".join(parts),
                )


async def _run(
    repository_id: UUID,
    pr_number: int,
    asker_id: UUID,
    channel_id: UUID,
    message_id: UUID,
) -> None:
    try:
        await run_pr_review_job(repository_id, pr_number, asker_id, channel_id, message_id)
    finally:
        await engine.dispose()


def run_pr_review_job_sync(
    repository_id: str,
    pr_number: int,
    asker_id: str,
    channel_id: str,
    message_id: str,
) -> None:
    asyncio.run(
        _run(
            UUID(repository_id),
            int(pr_number),
            UUID(asker_id),
            UUID(channel_id),
            UUID(message_id),
        )
    )
