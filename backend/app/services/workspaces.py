from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import set_request_context
from app.core.security import hash_token, utcnow
from app.models.channel import ChannelMember
from app.models.invite import Invite
from app.models.membership import Membership
from app.models.user import User
from app.models.workspace import Workspace
from app.services.channels import join_default_channel

DEFAULT_WORKSPACE_SETTINGS: dict[str, Any] = {
    "allowed_providers": ["gemini", "groq"],
    "allow_free_tier_keys": True,
    "default_share_scope": "channel",
    "decision_alerts": True,
}


def workspace_settings(workspace: Workspace) -> dict[str, Any]:
    merged = dict(DEFAULT_WORKSPACE_SETTINGS)
    merged.update(workspace.settings or {})
    return merged


class InviteError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail


async def create_workspace(
    session: AsyncSession, user: User, name: str
) -> tuple[Workspace, Membership]:
    await set_request_context(session, user_id=user.id)
    workspace = Workspace(name=name, owner_id=user.id, settings={})
    session.add(workspace)
    await session.flush()
    await set_request_context(session, user_id=user.id, workspace_id=workspace.id)
    membership = Membership(workspace_id=workspace.id, user_id=user.id, role="owner")
    session.add(membership)
    await session.flush()
    return workspace, membership


async def list_workspaces(session: AsyncSession, user: User) -> list[tuple[Workspace, str]]:
    await set_request_context(session, user_id=user.id)
    rows = await session.execute(
        select(Workspace, Membership.role)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .where(Membership.user_id == user.id)
        .order_by(Workspace.created_at)
    )
    return [(workspace, role) for workspace, role in rows.all()]


async def create_invite(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    created_by: UUID,
    email: str | None,
    role: str,
    frontend_origin: str,
) -> tuple[Invite, str]:
    raw = secrets.token_urlsafe(32)
    invite = Invite(
        workspace_id=workspace_id,
        email=email.lower() if email else None,
        token_hash=hash_token(raw),
        role=role,
        created_by=created_by,
        expires_at=utcnow() + timedelta(days=7),
    )
    session.add(invite)
    await session.flush()
    link = f"{frontend_origin}/invite/{raw}"
    return invite, link


async def accept_invite(session: AsyncSession, *, raw_token: str, user: User) -> Membership:
    token_hash = hash_token(raw_token)
    await set_request_context(session, user_id=user.id, invite_token_hash=token_hash)
    invite = await session.scalar(select(Invite).where(Invite.token_hash == token_hash))
    if invite is None:
        raise InviteError(404, "invite not found")
    if invite.used_at is not None:
        raise InviteError(410, "invite already used")
    if invite.expires_at <= utcnow():
        raise InviteError(410, "invite expired")
    if invite.email and invite.email != user.email.lower():
        raise InviteError(
            403,
            "this invite is for another email address. Log in with that one, "
            "or ask your teammate for a link without an email",
        )

    await set_request_context(
        session, user_id=user.id, workspace_id=invite.workspace_id, invite_token_hash=token_hash
    )
    existing = await session.scalar(
        select(Membership).where(
            Membership.workspace_id == invite.workspace_id,
            Membership.user_id == user.id,
        )
    )
    if existing is not None:
        raise InviteError(409, "already a member")
    membership = Membership(workspace_id=invite.workspace_id, user_id=user.id, role=invite.role)
    session.add(membership)
    invite.used_at = utcnow()
    await session.flush()
    await join_default_channel(session, workspace_id=invite.workspace_id, user_id=user.id)
    return membership


async def update_member_role(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    actor_role: str,
    target_user_id: UUID,
    role: str,
) -> Membership:
    if role == "owner":
        raise InviteError(403, "cannot assign owner")
    if role not in {"admin", "member"}:
        raise InviteError(422, "invalid role")
    await set_request_context(session, workspace_id=workspace_id)
    target = await session.scalar(
        select(Membership).where(
            Membership.workspace_id == workspace_id,
            Membership.user_id == target_user_id,
        )
    )
    if target is None:
        raise InviteError(404, "member not found")
    if target.role == "owner":
        raise InviteError(403, "cannot change owner")
    if actor_role == "admin" and target.role == "admin":
        raise InviteError(403, "admins cannot change admins")
    target.role = role
    await session.flush()
    return target


async def update_workspace(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    actor_id: UUID,
    name: str | None = None,
    settings: dict[str, Any] | None = None,
) -> Workspace:
    await set_request_context(session, user_id=actor_id, workspace_id=workspace_id)
    workspace = await session.get(Workspace, workspace_id)
    if workspace is None:
        raise InviteError(404, "not found")
    if name is not None:
        workspace.name = name
    if settings is not None:
        merged = workspace_settings(workspace)
        merged.update({key: value for key, value in settings.items() if value is not None})
        workspace.settings = merged
    await session.flush()
    return workspace


async def list_members(
    session: AsyncSession, *, workspace_id: UUID, user_id: UUID
) -> list[tuple[Membership, User]]:
    await set_request_context(session, user_id=user_id, workspace_id=workspace_id)
    rows = await session.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.workspace_id == workspace_id)
        .order_by(Membership.created_at, Membership.id)
    )
    return [(membership, user) for membership, user in rows.all()]


async def delete_workspace(session: AsyncSession, *, workspace_id: UUID, user_id: UUID) -> None:
    await set_request_context(session, user_id=user_id, workspace_id=workspace_id)
    workspace = await session.get(Workspace, workspace_id)
    if workspace is None:
        raise InviteError(404, "not found")
    if workspace.owner_id != user_id:
        raise InviteError(403, "only the owner can delete a workspace")
    await session.delete(workspace)
    await session.flush()


async def remove_member(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    actor_role: str,
    target_user_id: UUID,
) -> None:
    await set_request_context(session, workspace_id=workspace_id)
    target = await session.scalar(
        select(Membership).where(
            Membership.workspace_id == workspace_id,
            Membership.user_id == target_user_id,
        )
    )
    if target is None:
        raise InviteError(404, "member not found")
    if target.role == "owner":
        owners = await session.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.workspace_id == workspace_id, Membership.role == "owner")
        )
        if (owners or 0) <= 1:
            raise InviteError(409, "cannot remove the last owner")
        if actor_role != "owner":
            raise InviteError(403, "only the owner can remove an owner")
    await session.execute(
        delete(ChannelMember).where(
            ChannelMember.workspace_id == workspace_id, ChannelMember.user_id == target_user_id
        )
    )
    await session.delete(target)
    await session.flush()
