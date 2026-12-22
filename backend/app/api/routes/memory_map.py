from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, require_workspace_role
from app.core.db import get_session
from app.schemas.memory_map import MemoryMapOut
from app.services.memory_map import build_memory_map

router = APIRouter(tags=["workspace"])


@router.get("/workspaces/{workspace_id}/memory-map", response_model=MemoryMapOut)
async def memory_map(
    ctx: WorkspaceContext = Depends(require_workspace_role()),
    session: AsyncSession = Depends(get_session),
) -> MemoryMapOut:
    return await build_memory_map(session, workspace_id=ctx.workspace_id, user_id=ctx.user.id)
