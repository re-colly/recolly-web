from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, select

from app.core.db import SessionLocal, engine, set_request_context
from app.models.decision import Decision
from app.models.memory import MemoryItem
from app.models.message import Message
from app.schemas.decision import DecisionOut
from app.services.chunking import chunk_text
from app.services.decisions import generate_decision_text
from app.services.events import publish_event
from app.services.memory import index_memory
from app.services.providers.base import NoProviderKeyError, ProviderError

logger = logging.getLogger(__name__)


async def generate_decision_proposal(
    workspace_id: UUID,
    channel_id: UUID,
    decision_id: UUID,
    asker_id: UUID,
) -> None:
    async with SessionLocal() as session:
        try:
            await set_request_context(session, user_id=asker_id, workspace_id=workspace_id)
            decision = await session.scalar(
                select(Decision).where(
                    Decision.id == decision_id,
                    Decision.workspace_id == workspace_id,
                    Decision.channel_id == channel_id,
                )
            )
            if decision is None or decision.status != "pending":
                return
            messages = list(
                (
                    await session.execute(
                        select(Message)
                        .where(
                            Message.workspace_id == workspace_id,
                            Message.channel_id == channel_id,
                            Message.id.in_([UUID(value) for value in decision.source_message_ids]),
                            Message.deleted_at.is_(None),
                        )
                        .order_by(Message.created_at, Message.id)
                    )
                )
                .scalars()
                .all()
            )
            title, summary = await generate_decision_text(
                session,
                workspace_id=workspace_id,
                asker_id=asker_id,
                messages=messages,
            )
            decision.title = title
            decision.summary = summary
            decision.status = "proposed"
            await session.commit()
            await publish_event(
                workspace_id,
                "channel",
                channel_id,
                {
                    "type": "decision.proposed",
                    "decision": jsonable_encoder(DecisionOut.model_validate(decision)),
                },
            )
        except Exception as exc:
            await session.rollback()
            try:
                await set_request_context(session, user_id=asker_id, workspace_id=workspace_id)
                decision = await session.scalar(
                    select(Decision).where(
                        Decision.id == decision_id,
                        Decision.workspace_id == workspace_id,
                        Decision.channel_id == channel_id,
                    )
                )
                if decision is not None and decision.status == "pending":
                    await session.delete(decision)
                    await session.commit()
            except Exception:
                await session.rollback()
                logger.exception("failed to clean up pending decision %s", decision_id)
            if isinstance(exc, (NoProviderKeyError, ProviderError)):
                reason = "no_key" if isinstance(exc, NoProviderKeyError) else exc.kind
                detail = str(exc)
            else:
                logger.exception("decision proposal failed decision_id=%s", decision_id)
                reason = "fatal"
                detail = "The decision proposal failed unexpectedly."
            await publish_event(
                workspace_id,
                "channel",
                channel_id,
                {
                    "type": "agent.error",
                    "decision_id": str(decision_id),
                    "scope_type": "channel",
                    "scope_id": str(channel_id),
                    "reason": reason,
                    "detail": detail,
                },
            )


async def index_confirmed_decision(
    workspace_id: UUID,
    channel_id: UUID,
    decision_id: UUID,
    actor_id: UUID,
) -> None:
    async with SessionLocal() as session:
        try:
            await set_request_context(session, user_id=actor_id, workspace_id=workspace_id)
            decision = await session.scalar(
                select(Decision).where(
                    Decision.id == decision_id,
                    Decision.workspace_id == workspace_id,
                    Decision.channel_id == channel_id,
                )
            )
            if decision is None or decision.status != "confirmed":
                return
            await session.execute(
                delete(MemoryItem).where(
                    MemoryItem.workspace_id == workspace_id,
                    MemoryItem.source_type == "decision",
                    MemoryItem.source_id == decision.id,
                )
            )
            content = f"Decision: {decision.title}\n\n{decision.summary}"
            chunks = chunk_text(content)
            for chunk in chunks:
                chunk.repo_ref = {
                    **(chunk.repo_ref or {}),
                    "decision_id": str(decision.id),
                    "channel_id": str(channel_id),
                    "title": decision.title,
                }
            try:
                await index_memory(
                    session,
                    chunks,
                    workspace_id=workspace_id,
                    scope_type="channel",
                    scope_id=channel_id,
                    source_type="decision",
                    source_id=decision.id,
                    author_id=decision.confirmed_by or decision.proposed_by or actor_id,
                )
                await session.commit()
            except (NoProviderKeyError, ProviderError):
                await session.rollback()
                logger.info(
                    "decision memory indexing skipped: no usable embedding provider "
                    "for workspace=%s decision=%s",
                    workspace_id,
                    decision_id,
                )
        except Exception:
            await session.rollback()
            logger.exception("decision indexing failed decision_id=%s", decision_id)


async def _run_proposal(
    workspace_id: UUID,
    channel_id: UUID,
    decision_id: UUID,
    asker_id: UUID,
) -> None:
    try:
        await generate_decision_proposal(workspace_id, channel_id, decision_id, asker_id)
    finally:
        await engine.dispose()


def run_decision_proposal_job_sync(
    workspace_id: str,
    channel_id: str,
    decision_id: str,
    asker_id: str,
) -> None:
    asyncio.run(
        _run_proposal(
            UUID(workspace_id),
            UUID(channel_id),
            UUID(decision_id),
            UUID(asker_id),
        )
    )


async def _run_index(
    workspace_id: UUID,
    channel_id: UUID,
    decision_id: UUID,
    actor_id: UUID,
) -> None:
    try:
        await index_confirmed_decision(workspace_id, channel_id, decision_id, actor_id)
    finally:
        await engine.dispose()


def index_decision_job_sync(
    workspace_id: str,
    channel_id: str,
    decision_id: str,
    actor_id: str,
) -> None:
    asyncio.run(
        _run_index(
            UUID(workspace_id),
            UUID(channel_id),
            UUID(decision_id),
            UUID(actor_id),
        )
    )
