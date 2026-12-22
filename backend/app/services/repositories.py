"""Keep the repositories of a workspace in step with what an admin picked on GitHub."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.memory import MemoryItem
from app.models.repository import RepoDocument, Repository, RepositoryWorkspace


async def remove_repository(session: AsyncSession, repository: Repository) -> None:
    """Delete a repository and everything Recolly saved from it."""
    # Wait for a read that is saving right now, so that nothing it saves is left behind.
    await session.refresh(repository, with_for_update=True)
    await session.execute(
        delete(MemoryItem).where(
            MemoryItem.source_type == "repo",
            MemoryItem.source_id.in_(
                select(RepoDocument.id).where(RepoDocument.repository_id == repository.id)
            ),
        )
    )
    await session.execute(delete(Repository).where(Repository.id == repository.id))


async def remove_installation_repositories(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    installation_id: int,
    only: Collection[int] | None = None,
    keep: Collection[int] = (),
) -> None:
    """Remove an installation's repositories, by GitHub id. Without ``only``, all but ``keep``."""
    repositories = await session.scalars(
        select(Repository).where(
            Repository.workspace_id == workspace_id,
            Repository.installation_id == installation_id,
        )
    )
    for repository in repositories.all():
        github_id = repository.github_repo_id
        if github_id not in keep and (only is None or github_id in only):
            await remove_repository(session, repository)


async def add_installation_repositories(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    installation_id: int,
    selected: list[dict[str, Any]],
    created_by: UUID | None,
) -> list[UUID]:
    """Add the selected repositories. Returns the ones that have to be read."""
    to_read: list[UUID] = []
    for item in selected:
        github_repo_id = item.get("id")
        full_name = item.get("full_name")
        if github_repo_id is None or not full_name:
            continue
        repository = await session.scalar(
            select(Repository).where(
                Repository.workspace_id == workspace_id,
                Repository.github_repo_id == int(github_repo_id),
            )
        )
        if repository is None:
            repository = Repository(
                workspace_id=workspace_id,
                github_repo_id=int(github_repo_id),
                installation_id=installation_id,
                full_name=str(full_name),
                default_branch=str(item.get("default_branch") or "main"),
                status="indexing",
                ignore_patterns=[],
                created_by=created_by,
            )
            session.add(repository)
            await session.flush()
            session.add(RepositoryWorkspace(repository_id=repository.id, workspace_id=workspace_id))
        elif repository.status != "indexed" or repository.installation_id != installation_id:
            # Installing the app again gives it a new id, and the old one stops working.
            repository.installation_id = installation_id
            repository.status = "indexing"
        else:
            continue
        to_read.append(repository.id)
    return to_read
