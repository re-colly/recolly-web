from __future__ import annotations

import re
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import set_request_context
from app.models.decision import Decision
from app.models.membership import Membership
from app.models.message import Message
from app.models.repository import RepoDocument, Repository, RepositoryWorkspace
from app.schemas.onboarding import OnboardingModuleOut, OnboardingSummaryOut
from app.services.channels import assert_channel_access


class OnboardingError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail


def _snippet(text: str, limit: int = 160) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


async def channel_onboarding_summary(
    session: AsyncSession, *, channel_id: UUID, user_id: UUID
) -> OnboardingSummaryOut:
    channel = await assert_channel_access(session, channel_id, user_id)
    await set_request_context(session, user_id=user_id, workspace_id=channel.workspace_id)
    message_count = int(
        await session.scalar(
            select(func.count())
            .select_from(Message)
            .where(
                Message.workspace_id == channel.workspace_id,
                Message.channel_id == channel.id,
                Message.deleted_at.is_(None),
            )
        )
        or 0
    )
    decisions = list(
        (
            await session.execute(
                select(Decision)
                .where(
                    Decision.workspace_id == channel.workspace_id,
                    Decision.channel_id == channel.id,
                    Decision.status == "confirmed",
                )
                .order_by(Decision.created_at.desc(), Decision.id.desc())
                .limit(5)
            )
        )
        .scalars()
        .all()
    )
    recent = list(
        (
            await session.execute(
                select(Message)
                .where(
                    Message.workspace_id == channel.workspace_id,
                    Message.channel_id == channel.id,
                    Message.deleted_at.is_(None),
                )
                .order_by(Message.created_at.desc(), Message.id.desc())
                .limit(3)
            )
        )
        .scalars()
        .all()
    )
    lines = [
        f"#{channel.name} has {message_count} messages and {len(decisions)} confirmed decision(s)."
    ]
    if decisions:
        lines.append("Recent decisions:")
        lines.extend(
            f"- {decision.title}: {_snippet(decision.summary, 180)}" for decision in decisions
        )
    if recent:
        lines.append("Recent discussion:")
        lines.extend(
            f"- {_snippet(message.body, 140)}" for message in reversed(recent) if message.body
        )
    return OnboardingSummaryOut(
        scope_type="channel",
        scope_id=channel.id,
        summary="\n".join(lines),
        source_count=message_count + len(decisions),
        modules=[],
    )


async def repository_onboarding_summary(
    session: AsyncSession, *, repository_id: UUID, user_id: UUID
) -> OnboardingSummaryOut:
    mapping = await session.scalar(
        select(RepositoryWorkspace).where(RepositoryWorkspace.repository_id == repository_id)
    )
    if mapping is None:
        raise OnboardingError(404, "repository not found")
    await set_request_context(session, user_id=user_id, workspace_id=mapping.workspace_id)
    membership = await session.scalar(
        select(Membership.id).where(
            Membership.workspace_id == mapping.workspace_id,
            Membership.user_id == user_id,
        )
    )
    if membership is None:
        raise OnboardingError(404, "repository not found")
    repository = await session.get(Repository, repository_id)
    if repository is None:
        raise OnboardingError(404, "repository not found")
    documents = list(
        (
            await session.execute(
                select(RepoDocument)
                .where(
                    RepoDocument.workspace_id == mapping.workspace_id,
                    RepoDocument.repository_id == repository.id,
                )
                .order_by(RepoDocument.kind, RepoDocument.path)
            )
        )
        .scalars()
        .all()
    )
    grouped: dict[str, list[RepoDocument]] = {}
    for document in documents:
        if document.kind == "file":
            module = document.path.split("/", 1)[0] + "/" if "/" in document.path else "root"
        else:
            module = f"{document.kind}s"
        grouped.setdefault(module, []).append(document)
    modules = [
        OnboardingModuleOut(
            module=module,
            document_count=len(items),
            sample_paths=[item.path for item in items[:3]],
            highlights=[
                _snippet(item.content, 160)
                for item in sorted(
                    items, key=lambda row: (not row.path.lower().startswith("readme"), row.path)
                )[:2]
                if item.content.strip()
            ],
        )
        for module, items in sorted(grouped.items())
    ]
    if not documents:
        summary = (
            f"{repository.full_name} has no indexed documents yet (status: {repository.status})."
        )
    else:
        module_list = ", ".join(
            f"{module} ({len(items)})" for module, items in sorted(grouped.items())
        )
        summary = (
            f"{repository.full_name} is indexed at commit "
            f"{repository.last_indexed_sha or 'unknown'} with {len(documents)} document(s) "
            f"across {len(grouped)} module(s): {module_list}."
        )
        readme = next(
            (
                document
                for document in documents
                if document.path.lower().startswith("readme") and document.content.strip()
            ),
            None,
        )
        if readme is not None:
            summary += f" README excerpt: {_snippet(readme.content, 300)}"
    return OnboardingSummaryOut(
        scope_type="repository",
        scope_id=repository.id,
        summary=summary,
        source_count=len(documents),
        modules=modules,
    )
