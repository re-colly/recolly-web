from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.db import set_request_context
from app.models.channel import Channel
from app.models.membership import Membership

pytestmark = pytest.mark.permissions


async def test_rls_hides_other_workspace_channels(session_factory, seeded_two_workspaces):
    first, _second = seeded_two_workspaces
    async with session_factory() as session:
        await set_request_context(session, user_id=first.owner_id, workspace_id=first.id)
        rows = (await session.execute(select(Channel))).scalars().all()
        assert {row.workspace_id for row in rows} == {first.id}


async def test_rls_without_where_still_limits_rows(session_factory, seeded_two_workspaces):
    _first, second = seeded_two_workspaces
    async with session_factory() as session:
        await set_request_context(session, user_id=second.owner_id, workspace_id=second.id)
        rows = (await session.execute(select(Channel))).scalars().all()
        assert len(rows) == 1
        assert rows[0].workspace_id == second.id


async def test_memberships_only_reveal_own_rows_without_workspace(
    session_factory, seeded_two_workspaces
):
    first, _second = seeded_two_workspaces
    async with session_factory() as session:
        await set_request_context(session, user_id=first.member_id)
        rows = (await session.execute(select(Membership))).scalars().all()
        assert {row.user_id for row in rows} == {first.member_id}
