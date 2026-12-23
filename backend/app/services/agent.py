from __future__ import annotations

import logging
import time
from dataclasses import asdict, dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import SessionLocal, set_request_context
from app.core.metrics import increment, observe
from app.models.membership import Membership
from app.models.message import Message, PrivateConversation, PrivateMessage
from app.models.provider_key import ProviderKey
from app.models.repository import RepoDocument
from app.models.usage import UsageRecord
from app.models.workspace import Workspace
from app.services.citations import validate_citations
from app.services.events import publish_event
from app.services.explain import build_trace
from app.services.memory import search_memory
from app.services.prompt import build_prompt
from app.services.providers.base import NoProviderKeyError, ProviderError
from app.services.providers.registry import generate_with_fallback
from app.services.workspaces import workspace_settings

logger = logging.getLogger(__name__)


@dataclass
class AgentJob:
    workspace_id: UUID
    scope_type: Literal["channel", "private"]
    scope_id: UUID
    message_id: UUID
    asker_id: UUID
    reply_id: UUID | None = None  # a failed answer to fill in again


async def _load_keys(
    session: AsyncSession, workspace_id: UUID, asker_id: UUID
) -> list[ProviderKey]:
    await set_request_context(session, user_id=asker_id, workspace_id=workspace_id)
    workspace = await session.get(Workspace, workspace_id)
    if workspace is None:
        return []
    settings = workspace_settings(workspace)
    allowed = list(settings.get("allowed_providers") or [])
    if not allowed:
        return []
    conditions = [ProviderKey.provider.in_(allowed)]
    if not settings.get("allow_free_tier_keys", True):
        conditions.append(ProviderKey.tier == "paid")
    user_keys = list(
        (
            await session.execute(
                select(ProviderKey)
                .where(
                    ProviderKey.owner_type == "user",
                    ProviderKey.owner_id == asker_id,
                    *conditions,
                )
                .order_by(ProviderKey.created_at)
            )
        )
        .scalars()
        .all()
    )
    workspace_keys = list(
        (
            await session.execute(
                select(ProviderKey)
                .where(
                    ProviderKey.owner_type == "workspace",
                    ProviderKey.workspace_id == workspace_id,
                    *conditions,
                )
                .order_by(ProviderKey.created_at)
            )
        )
        .scalars()
        .all()
    )
    return user_keys + workspace_keys


async def _recent_channel_messages(
    session: AsyncSession,
    channel_id: UUID,
    asker_id: UUID,
    workspace_id: UUID,
    thread_root_id: UUID | None = None,
) -> list[Message]:
    await set_request_context(session, user_id=asker_id, workspace_id=workspace_id)
    conditions = [Message.channel_id == channel_id, Message.deleted_at.is_(None)]
    if thread_root_id is not None:
        conditions.append(
            or_(Message.id == thread_root_id, Message.thread_root_id == thread_root_id)
        )
    rows = await session.execute(
        select(Message)
        .where(*conditions)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(12)
    )
    return list(reversed(rows.scalars().all()))


async def _recent_repo_activity(session: AsyncSession, workspace_id: UUID) -> list[RepoDocument]:
    """The newest pull requests and commits of the workspace's repositories, so questions such
    as "what is the latest update?" are answered by date and not by what reads alike."""
    happened_at = RepoDocument.metadata_json["at"].astext
    rows = await session.execute(
        select(RepoDocument)
        .where(
            RepoDocument.workspace_id == workspace_id,
            RepoDocument.kind.in_(("pull", "commit")),
            happened_at.is_not(None),
        )
        .order_by(happened_at.desc())
        .limit(8)
    )
    return list(rows.scalars().all())


async def _recent_private_messages(
    session: AsyncSession, conversation_id: UUID, asker_id: UUID, workspace_id: UUID
) -> list[PrivateMessage]:
    await set_request_context(session, user_id=asker_id, workspace_id=workspace_id)
    rows = await session.execute(
        select(PrivateMessage)
        .where(PrivateMessage.conversation_id == conversation_id)
        .order_by(PrivateMessage.created_at.desc(), PrivateMessage.id.desc())
        .limit(12)
    )
    return list(reversed(rows.scalars().all()))


def _message_event(message: Message | PrivateMessage) -> dict:
    return {
        "id": str(message.id),
        "workspace_id": str(message.workspace_id),
        "channel_id": str(message.channel_id) if isinstance(message, Message) else None,
        "thread_root_id": (
            str(message.thread_root_id)
            if isinstance(message, Message) and message.thread_root_id
            else None
        ),
        "conversation_id": (
            str(message.conversation_id) if isinstance(message, PrivateMessage) else None
        ),
        "author_id": str(message.author_id)
        if isinstance(message, Message)
        else str(message.user_id),
        "author_type": getattr(message, "author_type", "agent"),
        "body": message.body,
        "citations": message.citations,
        "status": message.status,
        "key_used": getattr(message, "key_used", None),
        "created_at": message.created_at,
    }


async def _emit(session: AsyncSession, job: AgentJob, event: dict) -> None:
    await publish_event(job.workspace_id, job.scope_type, job.scope_id, event)


async def _fail(
    session: AsyncSession,
    job: AgentJob,
    message: Message | PrivateMessage | None,
    *,
    reason: str,
    detail: str,
    partial: str = "",
) -> None:
    try:
        await set_request_context(session, user_id=job.asker_id, workspace_id=job.workspace_id)
        if message is not None:
            message.body = partial
            message.status = "failed"
            await session.commit()
        increment("agent_failures_total", reason=reason)
        await _emit(
            session,
            job,
            {
                "type": "agent.error",
                "message_id": str(message.id) if message else None,
                "reason": reason,
                "detail": detail,
            },
        )
    except Exception:
        logger.exception("failed to persist agent error")


async def _create_agent_message(
    session: AsyncSession, job: AgentJob, *, thread_root_id: UUID | None = None
) -> Message | PrivateMessage:
    if job.reply_id is not None:
        reply = await session.scalar(
            select(Message).where(
                Message.id == job.reply_id,
                Message.channel_id == job.scope_id,
                Message.status == "streaming",
                Message.deleted_at.is_(None),
            )
        )
        if reply is None:
            raise LookupError("answer to retry not found")
        return reply
    if job.scope_type == "channel":
        message = Message(
            workspace_id=job.workspace_id,
            channel_id=job.scope_id,
            thread_root_id=thread_root_id,
            author_id=job.asker_id,
            author_type="agent",
            client_id=None,
            body="",
            citations=[],
            status="streaming",
            trigger_message_id=job.message_id,
        )
    else:
        conversation = await session.scalar(
            select(PrivateConversation).where(
                PrivateConversation.id == job.scope_id,
                PrivateConversation.user_id == job.asker_id,
            )
        )
        if conversation is None:
            raise LookupError("private conversation not found")
        message = PrivateMessage(
            workspace_id=job.workspace_id,
            conversation_id=job.scope_id,
            user_id=job.asker_id,
            role="assistant",
            body="",
            citations=[],
            status="streaming",
        )
    session.add(message)
    await session.flush()
    return message


async def run_agent_job(job: AgentJob) -> None:
    async with SessionLocal() as session:
        trigger: Message | PrivateMessage | None = None
        agent_message: Message | PrivateMessage | None = None
        try:
            await set_request_context(session, user_id=job.asker_id, workspace_id=job.workspace_id)
            membership = await session.scalar(
                select(Membership.id).where(
                    Membership.workspace_id == job.workspace_id,
                    Membership.user_id == job.asker_id,
                )
            )
            if membership is None:
                logger.warning("agent asker is no longer a workspace member")
                return
            if job.scope_type == "channel":
                trigger = await session.scalar(
                    select(Message).where(
                        Message.id == job.message_id,
                        Message.channel_id == job.scope_id,
                    )
                )
            else:
                trigger = await session.scalar(
                    select(PrivateMessage).where(
                        PrivateMessage.id == job.message_id,
                        PrivateMessage.conversation_id == job.scope_id,
                        PrivateMessage.user_id == job.asker_id,
                    )
                )
            if trigger is None:
                logger.warning("agent trigger message not found")
                return
            thread_root_id = (
                trigger.thread_root_id
                if isinstance(trigger, Message) and trigger.thread_root_id
                else None
            )

            started_event = "message.updated" if job.reply_id else "message.created"
            increment("agent_requests_total")
            keys = await _load_keys(session, job.workspace_id, job.asker_id)
            if not keys:
                agent_message = await _create_agent_message(
                    session, job, thread_root_id=thread_root_id
                )
                await session.commit()
                await _emit(
                    session,
                    job,
                    {"type": started_event, "message": _message_event(agent_message)},
                )
                await _fail(
                    session,
                    job,
                    agent_message,
                    reason="no_key",
                    detail="Add a Gemini or Groq key in Settings to use the agent.",
                    partial="I could not answer because no provider key is configured.",
                )
                return

            question = trigger.body.replace("@agent", "").strip() or trigger.body
            if job.scope_type == "channel":
                recent = await _recent_channel_messages(
                    session,
                    job.scope_id,
                    job.asker_id,
                    job.workspace_id,
                    thread_root_id=thread_root_id,
                )
            else:
                recent = await _recent_private_messages(
                    session, job.scope_id, job.asker_id, job.workspace_id
                )

            try:
                hits = await search_memory(
                    session,
                    workspace_id=job.workspace_id,
                    user_id=job.asker_id,
                    query=question,
                    limit=8,
                    audience_channel_id=job.scope_id if job.scope_type == "channel" else None,
                )
            except NoProviderKeyError:
                hits = []
            # The question itself is indexed too, but it is not a source.
            hits = [hit for hit in hits if hit.source_id != trigger.id]
            if job.scope_type == "private":
                hits = [hit for hit in hits if hit.scope_type != "channel"]

            activity = await _recent_repo_activity(session, job.workspace_id)
            prompt = build_prompt(question, hits, recent, activity)
            agent_message = await _create_agent_message(session, job, thread_root_id=thread_root_id)
            await session.commit()
            await set_request_context(session, user_id=job.asker_id, workspace_id=job.workspace_id)
            await _emit(
                session, job, {"type": started_event, "message": _message_event(agent_message)}
            )

            text = ""
            provider_name = keys[0].provider
            key_owner = ""
            stream_started = time.perf_counter()
            first_delta_at: float | None = None
            try:
                async for delta in generate_with_fallback(prompt, keys, stream=True):
                    if first_delta_at is None:
                        first_delta_at = time.perf_counter()
                        observe(
                            "agent_time_to_first_token_seconds",
                            first_delta_at - stream_started,
                        )
                    text += delta.text
                    provider_name = delta.provider
                    key_owner = delta.key_owner
                    await _emit(
                        session,
                        job,
                        {
                            "type": "message.delta",
                            "message_id": str(agent_message.id),
                            "delta": delta.text,
                        },
                    )
            except Exception as exc:
                observe("agent_duration_seconds", time.perf_counter() - stream_started)
                kind = exc.kind if isinstance(exc, ProviderError) else "fatal"
                await _fail(
                    session,
                    job,
                    agent_message,
                    reason=kind,
                    detail=str(exc) or "provider failed",
                    partial=text,
                )
                return
            observe("agent_duration_seconds", time.perf_counter() - stream_started)

            allowed = {f"S{index}" for index in range(1, len(hits) + 1)}
            cleaned, citations = validate_citations(text or "", allowed)
            by_id = {f"S{index}": hit for index, hit in enumerate(hits, start=1)}
            for citation in citations:
                hit = by_id.get(citation.id)
                if hit is None:
                    continue
                citation.source_type = hit.source_type
                citation.source_id = str(hit.source_id)
                citation.snippet = hit.content[:300]
                citation.scope_type = hit.scope_type
                citation.scope_id = str(hit.scope_id)
                citation.repo_ref = hit.repo_ref
                citation.label = hit.repo_ref.get("path") if hit.repo_ref else hit.source_type
            agent_message.body = cleaned
            agent_message.status = "complete"
            agent_message.citations = [asdict(citation) for citation in citations]
            agent_message.trace = build_trace(
                hits,
                used={citation.id for citation in citations},
                recent_count=len(recent),
                provider=provider_name,
            )
            if isinstance(agent_message, Message) and key_owner:
                agent_message.key_used = {"owner": key_owner, "provider": provider_name}
            usage = UsageRecord(
                workspace_id=job.workspace_id,
                user_id=job.asker_id,
                provider=provider_name,
                request_type="agent_reply",
                input_tokens=sum(len(message.content) for message in prompt) // 4,
                output_tokens=len(text) // 4,
            )
            session.add(usage)
            await session.commit()
            await _emit(
                session,
                job,
                {"type": "message.completed", "message": _message_event(agent_message)},
            )
        except Exception:
            logger.exception("agent job failed")
            if agent_message is not None:
                await _fail(
                    session,
                    job,
                    agent_message,
                    reason="fatal",
                    detail="The agent failed unexpectedly.",
                )
