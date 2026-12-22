"""How a workspace's people, channels, decisions and repositories connect."""

from __future__ import annotations

from collections import Counter
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import set_request_context
from app.models.channel import Channel
from app.models.decision import Decision
from app.models.message import Message
from app.models.repository import Repository
from app.models.user import User
from app.schemas.memory_map import MapEdge, MapNode, MemoryMapOut
from app.services.channels import visible_channel_ids

MAX_CHANNELS = 30
MAX_PEOPLE = 40
MAX_DECISIONS = 40
MAX_REPOSITORIES = 20
MAX_CITING_MESSAGES = 1000


async def build_memory_map(
    session: AsyncSession, *, workspace_id: UUID, user_id: UUID
) -> MemoryMapOut:
    """Built only from channels this person can read."""
    await set_request_context(session, user_id=user_id, workspace_id=workspace_id)
    visible = await visible_channel_ids(session, workspace_id, user_id)
    posts = (
        await session.execute(
            select(Message.author_id, Message.channel_id, func.count())
            .where(
                Message.channel_id.in_(visible),
                Message.author_type == "user",
                Message.deleted_at.is_(None),
            )
            .group_by(Message.author_id, Message.channel_id)
        )
    ).all()
    by_channel: Counter[UUID] = Counter()
    for _, channel_id, count in posts:
        by_channel[channel_id] += count
    channels = sorted(
        await session.scalars(
            select(Channel).where(Channel.id.in_(visible), Channel.archived_at.is_(None))
        ),
        key=lambda channel: -by_channel[channel.id],
    )[:MAX_CHANNELS]
    shown = {channel.id for channel in channels}

    decisions = (
        await session.scalars(
            select(Decision)
            .where(Decision.channel_id.in_(shown), Decision.status == "confirmed")
            .order_by(Decision.confirmed_at.desc())
            .limit(MAX_DECISIONS)
        )
    ).all()
    source_ids = [UUID(value) for item in decisions for value in item.source_message_ids]
    authors = dict(
        (
            await session.execute(
                select(Message.id, Message.author_id).where(
                    Message.id.in_(source_ids),
                    Message.author_type == "user",
                    Message.deleted_at.is_(None),
                )
            )
        )
        .tuples()
        .all()
    )

    edges: list[MapEdge] = []
    activity: Counter[UUID] = Counter()
    for author_id, channel_id, count in posts:
        if channel_id in shown:
            activity[author_id] += count
    for decision in decisions:
        people = {decision.proposed_by, decision.confirmed_by}
        people |= {authors.get(UUID(value)) for value in decision.source_message_ids}
        node = f"decision:{decision.id}"
        edges.append(
            MapEdge(source=node, target=f"channel:{decision.channel_id}", kind="decided_in")
        )
        for person in people - {None}:
            activity[person] += 1
            edges.append(MapEdge(source=f"person:{person}", target=node, kind="took_part"))
    people_ids = {person for person, _ in activity.most_common(MAX_PEOPLE)}
    users = (await session.scalars(select(User).where(User.id.in_(people_ids)))).all()
    for author_id, channel_id, count in posts:
        if channel_id in shown and author_id in people_ids:
            edges.append(
                MapEdge(
                    source=f"person:{author_id}",
                    target=f"channel:{channel_id}",
                    kind="posted",
                    weight=count,
                )
            )

    repositories = (
        await session.scalars(
            select(Repository)
            .where(Repository.workspace_id == workspace_id)
            .order_by(Repository.full_name)
            .limit(MAX_REPOSITORIES)
        )
    ).all()
    by_name = {repository.full_name: repository.id for repository in repositories}
    cited: Counter[tuple[UUID, UUID]] = Counter()
    if by_name:
        answers = await session.execute(
            select(Message.channel_id, Message.citations)
            .where(
                Message.channel_id.in_(shown),
                Message.author_type == "agent",
                Message.deleted_at.is_(None),
                func.jsonb_array_length(Message.citations) > 0,
            )
            .order_by(Message.created_at.desc())
            .limit(MAX_CITING_MESSAGES)
        )
        for channel_id, citations in answers.all():
            names = {(item.get("repo_ref") or {}).get("repository") for item in citations}
            for name in names & by_name.keys():
                cited[(channel_id, by_name[name])] += 1
    for (channel_id, repository_id), count in cited.items():
        edges.append(
            MapEdge(
                source=f"channel:{channel_id}",
                target=f"repository:{repository_id}",
                kind="cited",
                weight=count,
            )
        )

    nodes = [
        MapNode(
            id=f"channel:{channel.id}",
            kind="channel",
            label=channel.name,
            weight=max(1, by_channel[channel.id]),
        )
        for channel in channels
    ]
    nodes += [
        MapNode(
            id=f"person:{user.id}",
            kind="person",
            label=user.display_name or (user.email or "Teammate").split("@")[0],
            weight=max(1, activity[user.id]),
        )
        for user in users
    ]
    nodes += [
        MapNode(id=f"decision:{item.id}", kind="decision", label=item.title) for item in decisions
    ]
    nodes += [
        MapNode(id=f"repository:{item.id}", kind="repository", label=item.full_name)
        for item in repositories
    ]
    known = {node.id for node in nodes}
    return MemoryMapOut(
        nodes=nodes, edges=[edge for edge in edges if {edge.source, edge.target} <= known]
    )
