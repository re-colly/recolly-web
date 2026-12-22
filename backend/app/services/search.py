from __future__ import annotations

from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import set_request_context
from app.models.decision import Decision
from app.models.message import Message
from app.models.repository import RepoDocument, Repository
from app.schemas.search import SearchHitOut
from app.services.channels import visible_channel_ids
from app.services.memory import search_memory
from app.services.traceability import extract_repo_ref


def _like(query: str) -> str:
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def search_workspace(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    user_id: UUID,
    query: str,
    limit: int = 10,
) -> list[SearchHitOut]:
    await set_request_context(session, user_id=user_id, workspace_id=workspace_id)
    results: list[SearchHitOut] = []
    seen: set[tuple[str, UUID]] = set()
    for hit in await search_memory(
        session,
        workspace_id=workspace_id,
        user_id=user_id,
        query=query,
        limit=limit,
    ):
        results.append(
            SearchHitOut(
                id=hit.id,
                content=hit.content,
                source_type=hit.source_type,
                source_id=hit.source_id,
                scope_type=hit.scope_type,
                scope_id=hit.scope_id,
                repo_ref=hit.repo_ref,
                score=hit.score,
            )
        )
        seen.add((hit.source_type, hit.source_id))

    pattern = _like(query)
    channels = await visible_channel_ids(session, workspace_id, user_id)
    if channels and len(results) < limit:
        messages = (
            await session.execute(
                select(Message)
                .where(
                    Message.workspace_id == workspace_id,
                    Message.channel_id.in_(channels),
                    Message.deleted_at.is_(None),
                    Message.body.ilike(pattern, escape="\\"),
                )
                .order_by(Message.created_at.desc(), Message.id.desc())
                .limit(limit)
            )
        ).scalars()
        for message in messages:
            key = ("message", message.id)
            if key in seen or len(results) >= limit:
                continue
            seen.add(key)
            results.append(
                SearchHitOut(
                    id=message.id,
                    content=message.body[:2000],
                    source_type="message",
                    source_id=message.id,
                    scope_type="channel",
                    scope_id=message.channel_id,
                    repo_ref=extract_repo_ref(message.body) or None,
                    score=0.2,
                )
            )

        decisions = (
            await session.execute(
                select(Decision)
                .where(
                    Decision.workspace_id == workspace_id,
                    Decision.channel_id.in_(channels),
                    Decision.status.in_(("proposed", "confirmed")),
                    or_(
                        Decision.title.ilike(pattern, escape="\\"),
                        Decision.summary.ilike(pattern, escape="\\"),
                    ),
                )
                .order_by(Decision.created_at.desc(), Decision.id.desc())
                .limit(limit)
            )
        ).scalars()
        for decision in decisions:
            key = ("decision", decision.id)
            if key in seen or len(results) >= limit:
                continue
            seen.add(key)
            results.append(
                SearchHitOut(
                    id=decision.id,
                    content=f"{decision.title}\n\n{decision.summary}"[:2000],
                    source_type="decision",
                    source_id=decision.id,
                    scope_type="channel",
                    scope_id=decision.channel_id,
                    repo_ref=extract_repo_ref(f"{decision.title} {decision.summary}") or None,
                    score=0.2,
                )
            )

    if len(results) < limit:
        documents = (
            await session.execute(
                select(RepoDocument, Repository.full_name)
                .join(Repository, Repository.id == RepoDocument.repository_id)
                .where(
                    RepoDocument.workspace_id == workspace_id,
                    or_(
                        RepoDocument.path.ilike(pattern, escape="\\"),
                        RepoDocument.content.ilike(pattern, escape="\\"),
                    ),
                )
                .order_by(RepoDocument.path)
                .limit(limit)
            )
        ).all()
        for document, full_name in documents:
            key = ("repo", document.id)
            if key in seen or len(results) >= limit:
                continue
            seen.add(key)
            repo_ref = {
                "repository_id": str(document.repository_id),
                "repository": full_name,
                "path": document.path,
                "document_kind": document.kind,
                **extract_repo_ref(document.content[:2000]),
            }
            number = document.metadata_json.get("number")
            if number is not None:
                if document.kind == "issue":
                    repo_ref["issue_number"] = number
                elif document.kind == "pull":
                    repo_ref["pr_number"] = number
            if document.kind == "commit":
                repo_ref["commit_sha"] = document.sha
            results.append(
                SearchHitOut(
                    id=document.id,
                    content=document.content[:2000],
                    source_type="repo",
                    source_id=document.id,
                    scope_type="workspace",
                    scope_id=workspace_id,
                    repo_ref=repo_ref,
                    score=0.15,
                )
            )
    return results[:limit]
