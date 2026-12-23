from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import set_request_context
from app.core.metrics import increment
from app.models.membership import Membership
from app.models.memory import MemoryItem
from app.services.channels import shared_channel_ids, visible_channel_ids
from app.services.chunking import MemoryChunk
from app.services.embeddings import embed_texts
from app.services.providers.base import LLMProvider, NoProviderKeyError, ProviderError
from app.services.traceability import extract_repo_ref


@dataclass
class MemoryHit:
    id: UUID
    content: str
    source_type: str
    source_id: UUID
    scope_type: str
    scope_id: UUID
    repo_ref: dict[str, Any] | None
    score: float


async def index_memory(
    session: AsyncSession,
    chunks: list[MemoryChunk],
    *,
    workspace_id: UUID,
    scope_type: str,
    scope_id: UUID,
    source_type: str,
    source_id: UUID,
    author_id: UUID,
    embeddings: Sequence[list[float] | None] | None = None,
    provider: LLMProvider | None = None,
) -> list[UUID]:
    if not chunks:
        return []
    await set_request_context(session, user_id=author_id, workspace_id=workspace_id)
    if embeddings is None:
        embeddings = await embed_texts(
            session,
            workspace_id=workspace_id,
            user_id=author_id,
            texts=[chunk.content for chunk in chunks],
            provider=provider,
        )
    if len(embeddings) != len(chunks):
        raise ValueError("embedding count does not match chunk count")
    rows: list[MemoryItem] = []
    model = get_settings().gemini_embedding_model
    for chunk, vector in zip(chunks, embeddings, strict=True):
        repo_ref = dict(chunk.repo_ref) if chunk.repo_ref else None
        # Repository documents already carry their own PR or commit. Guessing one from the
        # text would label a file that mentions "PR #18" as that pull request.
        extracted = {} if source_type == "repo" else extract_repo_ref(chunk.content)
        if extracted:
            if repo_ref is None:
                repo_ref = extracted
            else:
                for key, value in extracted.items():
                    repo_ref.setdefault(key, value)
        row = MemoryItem(
            workspace_id=workspace_id,
            source_type=source_type,
            source_id=source_id,
            scope_type=scope_type,
            scope_id=scope_id,
            author_id=author_id,
            content=chunk.content,
            embedding=vector,
            repo_ref=repo_ref,
            embedding_model=model,
        )
        session.add(row)
        rows.append(row)
    await session.flush()
    return [row.id for row in rows]


async def search_memory(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    user_id: UUID,
    query: str,
    limit: int = 10,
    query_embedding: list[float] | None = None,
    provider: LLMProvider | None = None,
    audience_channel_id: UUID | None = None,
) -> list[MemoryHit]:
    """Search what this person may see.

    Set ``audience_channel_id`` when the result is shown to a whole channel. It leaves out
    this person's private memory and other restricted channels.
    """
    await set_request_context(session, user_id=user_id, workspace_id=workspace_id)
    membership = await session.scalar(
        select(Membership.id).where(
            Membership.workspace_id == workspace_id,
            Membership.user_id == user_id,
        )
    )
    if membership is None:
        increment("retrieval_searches_total")
        return []
    channels = await visible_channel_ids(session, workspace_id, user_id)
    if audience_channel_id is not None:
        channels &= await shared_channel_ids(session, workspace_id, audience_channel_id)
    scope_filter = or_(
        and_(MemoryItem.scope_type == "user", MemoryItem.scope_id == user_id)
        if audience_channel_id is None
        else False,
        and_(
            MemoryItem.scope_type == "channel",
            MemoryItem.scope_id.in_(channels) if channels else False,
        ),
        and_(
            MemoryItem.scope_type == "workspace",
            MemoryItem.scope_id == workspace_id,
        ),
    )
    base_conditions = [
        MemoryItem.workspace_id == workspace_id,
        MemoryItem.embedding_model == get_settings().gemini_embedding_model,
        scope_filter,
    ]

    if query_embedding is None:
        try:
            vectors = await embed_texts(
                session,
                workspace_id=workspace_id,
                user_id=user_id,
                texts=[query],
                provider=provider,
            )
            query_embedding = vectors[0]
        except (NoProviderKeyError, ProviderError, httpx.HTTPError):
            # Keyword search still works without an embedding.
            query_embedding = None

    if query_embedding is not None:
        result = await session.execute(
            select(
                MemoryItem,
                MemoryItem.embedding.cosine_distance(query_embedding).label("distance"),
            )
            .where(*base_conditions, MemoryItem.embedding.is_not(None))
            .order_by("distance")
            .limit(50)
        )
        vector_rows = result.all()
    else:
        vector_rows = []

    query_ts = func.websearch_to_tsquery("english", query)
    keyword_rows = await session.execute(
        select(MemoryItem, func.ts_rank_cd(MemoryItem.tsv, query_ts).label("rank"))
        .where(*base_conditions, MemoryItem.tsv.op("@@")(query_ts))
        .order_by(func.ts_rank_cd(MemoryItem.tsv, query_ts).desc())
        .limit(50)
    )

    scores: dict[UUID, float] = {}
    by_id: dict[UUID, MemoryItem] = {}
    for rank, (item, _distance) in enumerate(vector_rows):
        scores[item.id] = scores.get(item.id, 0.0) + 1.0 / (60 + rank + 1)
        by_id[item.id] = item
    for rank, (item, _rank) in enumerate(keyword_rows.all()):
        scores[item.id] = scores.get(item.id, 0.0) + 1.0 / (60 + rank + 1)
        by_id[item.id] = item

    ordered = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)[:limit]
    hits = [
        MemoryHit(
            id=item_id,
            content=by_id[item_id].content,
            source_type=by_id[item_id].source_type,
            source_id=by_id[item_id].source_id,
            scope_type=by_id[item_id].scope_type,
            scope_id=by_id[item_id].scope_id,
            repo_ref=by_id[item_id].repo_ref,
            score=score,
        )
        for item_id, score in ordered
    ]
    increment("retrieval_searches_total")
    increment("retrieval_results_total", len(hits))
    if hits:
        increment("retrieval_queries_with_hits_total")
    return hits
