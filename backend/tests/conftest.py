from __future__ import annotations

import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa
from httpx import ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.db import SessionLocal, set_request_context
from app.core.security import create_access_token
from app.main import app
from app.models.channel import Channel, ChannelMember
from app.models.membership import Membership
from app.models.user import User
from app.models.workspace import Workspace

BACKEND_DIR = Path(__file__).resolve().parents[1]

TABLES = [
    "memory_items",
    "decision_alerts",
    "decisions",
    "channel_reads",
    "message_feedback",
    "message_reactions",
    "repo_documents",
    "repositories",
    "repository_workspaces",
    "github_installations",
    "usage_records",
    "shares",
    "private_messages",
    "private_conversations",
    "provider_keys",
    "messages",
    "refresh_tokens",
    "invites",
    "channel_members",
    "channels",
    "memberships",
    "workspaces",
    "users",
]


@dataclass
class SeededWorkspace:
    id: uuid.UUID
    owner_id: uuid.UUID
    owner_email: str
    channel_id: uuid.UUID
    member_id: uuid.UUID
    member_email: str
    member_token: str
    owner_token: str


@pytest.fixture(scope="session", autouse=True)
def migrate_db():
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        check=True,
        capture_output=True,
    )


@pytest.fixture(autouse=True)
def disable_inline_message_index(monkeypatch):
    async def noop(**kwargs):
        return None

    monkeypatch.setattr("app.api.routes.messages.enqueue_message_index", noop)


@pytest.fixture(autouse=True)
async def clean_db():
    engine = create_async_engine(get_settings().database_url)
    async with engine.begin() as connection:
        await connection.execute(sa.text(f"TRUNCATE TABLE {', '.join(TABLES)} CASCADE"))
    await engine.dispose()
    try:
        from app.core.redis import close_redis, get_redis

        await get_redis().flushdb()
        await close_redis()
    except Exception:
        pass
    yield
    from app.core.db import engine as app_engine

    await app_engine.dispose()


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.fixture
def session_factory():
    return SessionLocal


@pytest.fixture
async def session():
    async with SessionLocal() as session:
        yield session


@pytest.fixture
def unique_email() -> str:
    return f"user-{uuid.uuid4().hex[:12]}@example.com"


async def _seed_workspace(session, email: str, name: str) -> SeededWorkspace:
    owner = User(email=email, password_hash="x")
    member = User(email=f"member-{uuid.uuid4().hex[:10]}@example.com", password_hash="x")
    session.add_all([owner, member])
    await session.flush()

    await set_request_context(session, user_id=owner.id)
    workspace = Workspace(name=name, owner_id=owner.id, settings={})
    session.add(workspace)
    await session.flush()

    await set_request_context(session, user_id=owner.id, workspace_id=workspace.id)
    session.add_all(
        [
            Membership(workspace_id=workspace.id, user_id=owner.id, role="owner"),
            Membership(workspace_id=workspace.id, user_id=member.id, role="member"),
        ]
    )
    channel = Channel(
        workspace_id=workspace.id,
        name="general",
        visibility="public",
        created_by=owner.id,
    )
    session.add(channel)
    await session.flush()
    for person in (owner, member):
        session.add(
            ChannelMember(workspace_id=workspace.id, channel_id=channel.id, user_id=person.id)
        )
    await session.flush()
    return SeededWorkspace(
        id=workspace.id,
        owner_id=owner.id,
        owner_email=owner.email,
        channel_id=channel.id,
        member_id=member.id,
        member_email=member.email,
        member_token=create_access_token(member.id),
        owner_token=create_access_token(owner.id),
    )


@pytest.fixture
async def seeded_two_workspaces(session):
    first = await _seed_workspace(session, "owner-a@example.com", "Workspace A")
    second = await _seed_workspace(session, "owner-b@example.com", "Workspace B")
    await session.commit()
    return first, second


@pytest.fixture
async def seeded_workspace(session):
    workspace = await _seed_workspace(session, "owner@example.com", "Acme")
    await session.commit()
    return workspace


@pytest.fixture
def auth_headers() -> callable:
    def build(user_id: uuid.UUID) -> dict[str, str]:
        return {"Authorization": f"Bearer {create_access_token(user_id)}"}

    return build
