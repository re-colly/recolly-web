from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, require_workspace_role
from app.core.db import get_session
from app.schemas.search import SearchHitOut
from app.schemas.usage import UsageOut
from app.services.search import search_workspace
from app.services.usage import workspace_usage

router = APIRouter(tags=["workspace"])


@router.get("/workspaces/{workspace_id}/search", response_model=list[SearchHitOut])
async def search(
    q: str = Query(min_length=1, max_length=500),
    limit: int = Query(default=10, ge=1, le=50),
    ctx: WorkspaceContext = Depends(require_workspace_role()),
    session: AsyncSession = Depends(get_session),
) -> list[SearchHitOut]:
    return await search_workspace(
        session,
        workspace_id=ctx.workspace_id,
        user_id=ctx.user.id,
        query=q,
        limit=limit,
    )


@router.get("/workspaces/{workspace_id}/usage", response_model=UsageOut)
async def usage(
    days: int = Query(default=30, ge=1, le=365),
    ctx: WorkspaceContext = Depends(require_workspace_role()),
    session: AsyncSession = Depends(get_session),
) -> UsageOut:
    elevated = ctx.membership.role in {"owner", "admin"}
    return await workspace_usage(
        session,
        workspace_id=ctx.workspace_id,
        user_id=ctx.user.id,
        elevated=elevated,
        days=days,
    )
