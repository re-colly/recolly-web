from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, get_current_user, require_workspace_role
from app.core.config import get_settings
from app.core.db import get_session
from app.models.user import User
from app.models.workspace import Workspace
from app.schemas.workspace import (
    InviteCreate,
    InviteOut,
    MemberOut,
    MemberUpdate,
    WorkspaceCreate,
    WorkspaceOut,
    WorkspaceSettings,
    WorkspaceSettingsUpdate,
    WorkspaceUpdate,
)
from app.services.workspaces import (
    InviteError,
    accept_invite,
    create_invite,
    create_workspace,
    delete_workspace,
    list_members,
    list_workspaces,
    remove_member,
    update_member_role,
    update_workspace,
    workspace_settings,
)

router = APIRouter(tags=["workspaces"])


def _out(workspace: Workspace, role: str) -> WorkspaceOut:
    return WorkspaceOut(
        id=workspace.id,
        name=workspace.name,
        owner_id=workspace.owner_id,
        role=role,
        settings=WorkspaceSettings.model_validate(workspace_settings(workspace)),
    )


@router.post("/workspaces", response_model=WorkspaceOut, status_code=status.HTTP_201_CREATED)
async def create(
    payload: WorkspaceCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> WorkspaceOut:
    workspace, membership = await create_workspace(session, user, payload.name)
    await session.commit()
    return _out(workspace, membership.role)


@router.get("/workspaces", response_model=list[WorkspaceOut])
async def index(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[WorkspaceOut]:
    rows = await list_workspaces(session, user)
    return [_out(ws, role) for ws, role in rows]


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceOut)
async def show(
    ctx: WorkspaceContext = Depends(require_workspace_role()),
    session: AsyncSession = Depends(get_session),
) -> WorkspaceOut:
    workspace = await session.get(Workspace, ctx.workspace_id)
    if workspace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    return _out(workspace, ctx.membership.role)


@router.patch("/workspaces/{workspace_id}", response_model=WorkspaceOut)
async def update(
    payload: WorkspaceUpdate,
    ctx: WorkspaceContext = Depends(require_workspace_role("owner", "admin")),
    session: AsyncSession = Depends(get_session),
) -> WorkspaceOut:
    settings = payload.settings.model_dump(exclude_unset=True) if payload.settings else None
    try:
        workspace = await update_workspace(
            session,
            workspace_id=ctx.workspace_id,
            actor_id=ctx.user.id,
            name=payload.name,
            settings=settings,
        )
    except InviteError as exc:
        await session.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    await session.commit()
    return _out(workspace, ctx.membership.role)


@router.patch("/workspaces/{workspace_id}/settings", response_model=WorkspaceOut)
async def update_settings(
    payload: dict[str, Any],
    ctx: WorkspaceContext = Depends(require_workspace_role("owner", "admin")),
    session: AsyncSession = Depends(get_session),
) -> WorkspaceOut:
    raw = payload.get("settings") if isinstance(payload.get("settings"), dict) else payload
    try:
        changes = WorkspaceSettingsUpdate.model_validate(raw).model_dump(exclude_unset=True)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=exc.errors()
        ) from None
    try:
        workspace = await update_workspace(
            session,
            workspace_id=ctx.workspace_id,
            actor_id=ctx.user.id,
            settings=changes,
        )
    except InviteError as exc:
        await session.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    await session.commit()
    return _out(workspace, ctx.membership.role)


@router.get("/workspaces/{workspace_id}/members", response_model=list[MemberOut])
async def members(
    ctx: WorkspaceContext = Depends(require_workspace_role()),
    session: AsyncSession = Depends(get_session),
) -> list[MemberOut]:
    rows = await list_members(session, workspace_id=ctx.workspace_id, user_id=ctx.user.id)
    return [
        MemberOut(
            user_id=membership.user_id,
            role=membership.role,
            email=user.email,
            display_name=user.display_name,
            github_login=user.github_login,
            joined_at=membership.created_at,
        )
        for membership, user in rows
    ]


@router.delete("/workspaces/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def destroy(
    ctx: WorkspaceContext = Depends(require_workspace_role("owner")),
    session: AsyncSession = Depends(get_session),
) -> None:
    try:
        await delete_workspace(session, workspace_id=ctx.workspace_id, user_id=ctx.user.id)
    except InviteError as exc:
        await session.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    await session.commit()


@router.post(
    "/workspaces/{workspace_id}/invites",
    response_model=InviteOut,
    status_code=status.HTTP_201_CREATED,
)
async def invite(
    payload: InviteCreate,
    ctx: WorkspaceContext = Depends(require_workspace_role("owner", "admin")),
    session: AsyncSession = Depends(get_session),
) -> InviteOut:
    record, link = await create_invite(
        session,
        workspace_id=ctx.workspace_id,
        created_by=ctx.user.id,
        email=str(payload.email) if payload.email else None,
        role=payload.role,
        frontend_origin=get_settings().frontend_origin,
    )
    await session.commit()
    return InviteOut(
        id=record.id,
        token=link.rsplit("/", 1)[-1],
        link=link,
        role=record.role,
        expires_at=record.expires_at,
    )


@router.post("/invites/{token}/accept", status_code=status.HTTP_201_CREATED)
async def accept(
    token: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    try:
        membership = await accept_invite(session, raw_token=token, user=user)
    except InviteError as exc:
        await session.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    await session.commit()
    return {"workspace_id": str(membership.workspace_id), "role": membership.role}


@router.patch("/workspaces/{workspace_id}/members/{user_id}", response_model=MemberOut)
async def patch_member(
    user_id: UUID,
    payload: MemberUpdate,
    ctx: WorkspaceContext = Depends(require_workspace_role("owner", "admin")),
    session: AsyncSession = Depends(get_session),
) -> MemberOut:
    try:
        membership = await update_member_role(
            session,
            workspace_id=ctx.workspace_id,
            actor_role=ctx.membership.role,
            target_user_id=user_id,
            role=payload.role,
        )
    except InviteError as exc:
        await session.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    await session.commit()
    return MemberOut(user_id=membership.user_id, role=membership.role)


@router.delete(
    "/workspaces/{workspace_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_member(
    user_id: UUID,
    ctx: WorkspaceContext = Depends(require_workspace_role("owner", "admin")),
    session: AsyncSession = Depends(get_session),
) -> None:
    try:
        await remove_member(
            session,
            workspace_id=ctx.workspace_id,
            actor_role=ctx.membership.role,
            target_user_id=user_id,
        )
    except InviteError as exc:
        await session.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    await session.commit()
