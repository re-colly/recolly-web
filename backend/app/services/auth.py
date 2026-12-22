from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import set_request_context
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    new_refresh_token,
    utcnow,
    verify_password,
)
from app.models.refresh_token import RefreshToken
from app.models.user import User


class DuplicateEmailError(Exception):
    pass


class InvalidRefreshTokenError(Exception):
    pass


def normalize_email(email: str) -> str:
    return email.strip().lower()


async def signup_user(
    session: AsyncSession, email: str, password: str, display_name: str | None = None
) -> User:
    normalized = normalize_email(email)
    existing = await session.scalar(select(User).where(User.email == normalized))
    if existing is not None:
        raise DuplicateEmailError
    name = (display_name or "").strip() or None
    user = User(email=normalized, password_hash=hash_password(password), display_name=name)
    session.add(user)
    await session.flush()
    return user


async def authenticate_user(session: AsyncSession, email: str, password: str) -> User | None:
    normalized = normalize_email(email)
    user = await session.scalar(select(User).where(User.email == normalized))
    if user is None or not user.password_hash:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


async def issue_refresh_token(session: AsyncSession, user: User) -> str:
    await set_request_context(session, user_id=user.id)
    raw, token_hash, expires_at = new_refresh_token()
    session.add(RefreshToken(user_id=user.id, token_hash=token_hash, expires_at=expires_at))
    await session.flush()
    return raw


async def issue_access_token(user: User) -> str:
    return create_access_token(user.id)


async def upsert_github_user(session: AsyncSession, github: dict) -> User:
    github_user_id = str(github["id"])
    login = github.get("login")
    email = github.get("email")
    user = await session.scalar(select(User).where(User.github_user_id == github_user_id))
    if user is None and email:
        user = await session.scalar(select(User).where(User.email == normalize_email(str(email))))
    if user is None:
        if not email:
            raise ValueError("GitHub account has no verified email")
        user = User(
            email=normalize_email(str(email)),
            display_name=(str(github.get("name") or "").strip() or login or "")[:80] or None,
            github_user_id=github_user_id,
            github_login=login,
        )
        session.add(user)
        await session.flush()
    else:
        user.github_user_id = github_user_id
        user.github_login = login
        await session.flush()
    return user


async def link_github_user(session: AsyncSession, user_id: UUID, github: dict) -> bool:
    """Link GitHub to an account. False if that GitHub account belongs to someone else."""
    github_user_id = str(github["id"])
    owner = await session.scalar(select(User).where(User.github_user_id == github_user_id))
    if owner is not None and owner.id != user_id:
        return False
    user = await session.get(User, user_id)
    if user is None:
        raise ValueError("account not found")
    user.github_user_id = github_user_id
    user.github_login = github.get("login")
    await session.flush()
    return True


async def rotate_refresh_token(session: AsyncSession, raw_token: str) -> tuple[User, str]:
    token_hash = hash_token(raw_token)
    await set_request_context(session, refresh_token_hash=token_hash)
    row = await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if row is None or row.revoked_at is not None or row.expires_at <= utcnow():
        raise InvalidRefreshTokenError
    user = await session.get(User, row.user_id)
    if user is None:
        raise InvalidRefreshTokenError

    await set_request_context(session, user_id=user.id)
    row.revoked_at = utcnow()
    raw, new_hash, expires_at = new_refresh_token()
    session.add(RefreshToken(user_id=user.id, token_hash=new_hash, expires_at=expires_at))
    await session.flush()
    return user, raw


async def revoke_refresh_token(session: AsyncSession, raw_token: str) -> None:
    token_hash = hash_token(raw_token)
    await set_request_context(session, refresh_token_hash=token_hash)
    row = await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if row is None or row.revoked_at is not None:
        return
    await set_request_context(session, user_id=row.user_id)
    row.revoked_at = utcnow()
    await session.flush()
