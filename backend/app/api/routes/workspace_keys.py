from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, require_workspace_role
from app.core.db import get_session
from app.models.provider_key import ProviderKey
from app.models.workspace import Workspace
from app.schemas.keys import KeyCreate, KeyOut, SharedKeyOut
from app.services.key_vault import encrypt_key, validate_key
from app.services.workspaces import workspace_settings

router = APIRouter(tags=["keys"])


def _out(row: ProviderKey) -> KeyOut:
    return KeyOut(
        id=row.id,
        provider=row.provider,
        tier=row.tier,
        masked="••••" + row.last4,
        created_at=row.created_at,
    )


async def _workspace(workspace_id: UUID, session: AsyncSession) -> Workspace:
    workspace = await session.get(Workspace, workspace_id)
    if workspace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    return workspace


@router.post(
    "/workspaces/{workspace_id}/keys",
    response_model=KeyOut,
    status_code=status.HTTP_201_CREATED,
)
async def create(
    payload: KeyCreate,
    ctx: WorkspaceContext = Depends(require_workspace_role("owner", "admin")),
    session: AsyncSession = Depends(get_session),
) -> KeyOut:
    workspace = await _workspace(ctx.workspace_id, session)
    settings = workspace_settings(workspace)
    if payload.provider not in settings["allowed_providers"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="provider is disabled for this workspace",
        )
    if payload.tier == "free" and not settings["allow_free_tier_keys"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="free tier keys are disabled for this workspace",
        )
    if not await validate_key(payload.provider, payload.key):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="provider key could not be validated",
        )
    encrypted = encrypt_key(payload.key)
    row = ProviderKey(
        workspace_id=ctx.workspace_id,
        owner_type="workspace",
        owner_id=ctx.user.id,
        provider=payload.provider,
        tier=payload.tier,
        ciphertext=encrypted.ciphertext,
        key_version=encrypted.key_version,
        last4=payload.key[-4:],
    )
    session.add(row)
    await session.commit()
    return _out(row)


@router.get("/workspaces/{workspace_id}/keys", response_model=list[KeyOut])
async def index(
    ctx: WorkspaceContext = Depends(require_workspace_role("owner", "admin")),
    session: AsyncSession = Depends(get_session),
) -> list[KeyOut]:
    rows = await session.execute(
        select(ProviderKey)
        .where(
            ProviderKey.owner_type == "workspace",
            ProviderKey.workspace_id == ctx.workspace_id,
        )
        .order_by(ProviderKey.created_at)
    )
    return [_out(row) for row in rows.scalars().all()]


@router.delete("/workspaces/{workspace_id}/keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def destroy(
    key_id: UUID,
    ctx: WorkspaceContext = Depends(require_workspace_role("owner", "admin")),
    session: AsyncSession = Depends(get_session),
) -> None:
    row = await session.scalar(
        select(ProviderKey).where(
            ProviderKey.id == key_id,
            ProviderKey.owner_type == "workspace",
            ProviderKey.workspace_id == ctx.workspace_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    await session.delete(row)
    await session.commit()


@router.get("/workspaces/{workspace_id}/keys/shared", response_model=list[SharedKeyOut])
async def shared(
    ctx: WorkspaceContext = Depends(require_workspace_role()),
    session: AsyncSession = Depends(get_session),
) -> list[SharedKeyOut]:
    """Which workspace keys members can fall back to, without any part of the key."""
    settings = workspace_settings(await _workspace(ctx.workspace_id, session))
    rows = await session.scalars(
        select(ProviderKey)
        .where(
            ProviderKey.owner_type == "workspace",
            ProviderKey.workspace_id == ctx.workspace_id,
            ProviderKey.provider.in_(settings["allowed_providers"]),
        )
        .order_by(ProviderKey.created_at)
    )
    return [
        SharedKeyOut(provider=row.provider, tier=row.tier)
        for row in rows
        if row.tier == "paid" or settings["allow_free_tier_keys"]
    ]
