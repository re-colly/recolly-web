from __future__ import annotations

import json
import logging
from uuid import UUID

import httpx
import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, get_current_user, require_workspace_role
from app.core.config import get_settings
from app.core.db import get_session, set_request_context
from app.models.membership import Membership
from app.models.message import Message
from app.models.repository import GitHubInstallation, RepoDocument, Repository, RepositoryWorkspace
from app.models.usage import UsageRecord
from app.models.user import User
from app.schemas.github import (
    InstallUrlOut,
    PullRequestOut,
    RepositoryCreate,
    RepositoryOut,
    RepositoryRemovedOut,
    ReviewRequest,
)
from app.schemas.message import MessageOut
from app.services.channels import ChannelError
from app.services.events import publish_event
from app.services.github_app import (
    GitHubVerificationError,
    create_install_state,
    decode_install_state,
    github_app_configured,
    install_url,
    list_installation_repositories,
    uninstall_app,
    verify_installation,
    verify_repository_in_installation,
    verify_webhook,
)
from app.services.github_indexer import GitHubClient, handle_webhook
from app.services.pr_review import (
    finalize_review,
    prepare_review_message,
    review_pr,
)
from app.services.providers.base import NoProviderKeyError, ProviderError
from app.services.repositories import (
    add_installation_repositories,
    remove_installation_repositories,
    remove_repository,
)
from app.workers.indexer import enqueue_index
from app.workers.queue import enqueue_pr_review

logger = logging.getLogger(__name__)

router = APIRouter(tags=["github"])


@router.get("/workspaces/{workspace_id}/github/install-url", response_model=InstallUrlOut)
async def get_install_url(
    ctx: WorkspaceContext = Depends(require_workspace_role("owner", "admin")),
) -> InstallUrlOut:
    if not get_settings().github_app_slug:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="connecting GitHub isn't set up on this server yet. "
            "Whoever runs it needs to add the GitHub App settings.",
        )
    state = create_install_state(workspace_id=str(ctx.workspace_id), user_id=str(ctx.user.id))
    return InstallUrlOut(url=install_url(state))


@router.get("/github/callback")
async def callback(
    installation_id: int | None = None,
    state: str = "",
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    """GitHub sends the admin's browser here after installing, so always go back to the app."""
    origin = get_settings().frontend_origin
    try:
        claims = decode_install_state(state)
    except jwt.PyJWTError:
        return RedirectResponse(f"{origin}/app", status_code=status.HTTP_303_SEE_OTHER)
    workspace_id = UUID(claims["workspace_id"])
    outcome = "connected"
    try:
        if installation_id is None:
            outcome = "failed"
        else:
            await _link_installation(
                session,
                installation_id=installation_id,
                workspace_id=workspace_id,
                user_id=UUID(claims["user_id"]),
            )
    except HTTPException as exc:
        outcome = "taken" if exc.status_code == status.HTTP_409_CONFLICT else "failed"
    return RedirectResponse(
        f"{origin}/w/{workspace_id}/settings/repos?github={outcome}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


async def _link_installation(
    session: AsyncSession, *, installation_id: int, workspace_id: UUID, user_id: UUID
) -> None:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid state")
    await set_request_context(session, user_id=user.id)
    membership = await session.scalar(
        select(Membership).where(
            Membership.workspace_id == workspace_id, Membership.user_id == user.id
        )
    )
    if membership is None or membership.role not in {"owner", "admin"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="forbidden")
    await set_request_context(session, user_id=user.id, workspace_id=workspace_id)

    try:
        await verify_installation(installation_id)
    except GitHubVerificationError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="could not verify GitHub installation",
        ) from None

    existing = await session.scalar(
        select(GitHubInstallation).where(GitHubInstallation.installation_id == installation_id)
    )
    if existing is not None:
        if existing.workspace_id != workspace_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="installation already linked to another workspace",
            )
    else:
        session.add(GitHubInstallation(workspace_id=workspace_id, installation_id=installation_id))

    repository_ids: list[UUID] = []
    if github_app_configured():
        try:
            selected = await list_installation_repositories(installation_id)
        except (httpx.HTTPError, RuntimeError):
            logger.warning(
                "could not list selected repositories for installation %s",
                installation_id,
                exc_info=True,
            )
        else:
            await remove_installation_repositories(
                session,
                workspace_id=workspace_id,
                installation_id=installation_id,
                keep={int(item["id"]) for item in selected if item.get("id") is not None},
            )
            repository_ids = await add_installation_repositories(
                session,
                workspace_id=workspace_id,
                installation_id=installation_id,
                selected=selected,
                created_by=user.id,
            )

    await session.commit()
    for repository_id in repository_ids:
        await enqueue_index(repository_id)


@router.get("/workspaces/{workspace_id}/repositories", response_model=list[RepositoryOut])
async def list_repositories(
    ctx: WorkspaceContext = Depends(require_workspace_role()),
    session: AsyncSession = Depends(get_session),
) -> list[RepositoryOut]:
    rows = await session.execute(
        select(Repository)
        .where(Repository.workspace_id == ctx.workspace_id)
        .order_by(Repository.created_at)
    )
    counts = dict(
        (
            await session.execute(
                select(RepoDocument.repository_id, func.count())
                .where(RepoDocument.workspace_id == ctx.workspace_id)
                .group_by(RepoDocument.repository_id)
            )
        ).all()
    )
    return [
        RepositoryOut.model_validate(row).model_copy(
            update={"documents_read": counts.get(row.id, 0)}
        )
        for row in rows.scalars().all()
    ]


@router.post(
    "/workspaces/{workspace_id}/repositories/{repository_id}/index",
    response_model=RepositoryOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def read_repository_again(
    repository_id: UUID,
    ctx: WorkspaceContext = Depends(require_workspace_role("owner", "admin")),
    session: AsyncSession = Depends(get_session),
) -> RepositoryOut:
    repository = await session.scalar(
        select(Repository).where(
            Repository.id == repository_id, Repository.workspace_id == ctx.workspace_id
        )
    )
    if repository is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="repository not found")
    repository.status = "indexing"
    await session.commit()
    await enqueue_index(repository.id)
    return RepositoryOut.model_validate(repository)


@router.delete(
    "/workspaces/{workspace_id}/repositories/{repository_id}", response_model=RepositoryRemovedOut
)
async def disconnect_repository(
    repository_id: UUID,
    ctx: WorkspaceContext = Depends(require_workspace_role("owner", "admin")),
    session: AsyncSession = Depends(get_session),
) -> RepositoryRemovedOut:
    """Forget a repository. Removing an installation's last one also uninstalls the app."""
    repository = await session.scalar(
        select(Repository).where(
            Repository.id == repository_id, Repository.workspace_id == ctx.workspace_id
        )
    )
    if repository is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="repository not found")
    installation_id = repository.installation_id
    await remove_repository(session, repository)
    others = await session.scalar(
        select(func.count())
        .select_from(Repository)
        .where(
            Repository.workspace_id == ctx.workspace_id,
            Repository.installation_id == installation_id,
        )
    )
    link = await session.scalar(
        select(GitHubInstallation).where(
            GitHubInstallation.workspace_id == ctx.workspace_id,
            GitHubInstallation.installation_id == installation_id,
        )
    )
    await session.commit()
    # Only an installation that this workspace connected may be uninstalled from here.
    if others or link is None:
        return RepositoryRemovedOut(uninstalled=None)
    uninstalled = await uninstall_app(installation_id)
    if uninstalled:
        await session.execute(delete(GitHubInstallation).where(GitHubInstallation.id == link.id))
        await session.commit()
    return RepositoryRemovedOut(uninstalled=uninstalled)


async def _repository_for_user(
    session: AsyncSession,
    *,
    repository_id: UUID,
    user_id: UUID,
    expected_workspace_id: UUID | None = None,
) -> Repository:
    mapping = await session.scalar(
        select(RepositoryWorkspace).where(RepositoryWorkspace.repository_id == repository_id)
    )
    if mapping is None or (
        expected_workspace_id is not None and mapping.workspace_id != expected_workspace_id
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="repository not found")
    await set_request_context(session, user_id=user_id, workspace_id=mapping.workspace_id)
    membership = await session.scalar(
        select(Membership.id).where(
            Membership.workspace_id == mapping.workspace_id,
            Membership.user_id == user_id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="repository not found")
    repository = await session.get(Repository, repository_id)
    if repository is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="repository not found")
    return repository


def _pull_out(payload: dict) -> PullRequestOut:
    user = payload.get("user") or {}
    head = payload.get("head") or {}
    base = payload.get("base") or {}
    return PullRequestOut(
        number=int(payload["number"]),
        title=str(payload.get("title") or ""),
        body=payload.get("body"),
        state=str(payload.get("state") or "open"),
        draft=bool(payload.get("draft", False)),
        author=user.get("login") if isinstance(user, dict) else None,
        html_url=payload.get("html_url"),
        head_ref=head.get("ref") if isinstance(head, dict) else None,
        base_ref=base.get("ref") if isinstance(base, dict) else None,
        created_at=payload.get("created_at"),
        updated_at=payload.get("updated_at"),
    )


async def _list_pulls(
    *,
    repository_id: UUID,
    state: str,
    user: User,
    session: AsyncSession,
    expected_workspace_id: UUID | None = None,
) -> list[PullRequestOut]:
    repository = await _repository_for_user(
        session,
        repository_id=repository_id,
        user_id=user.id,
        expected_workspace_id=expected_workspace_id,
    )
    try:
        pulls = await GitHubClient(repository.installation_id).list_pulls(
            repository.full_name, state=state
        )
    except httpx.HTTPError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="GitHub request failed"
        ) from None
    return [_pull_out(payload) for payload in pulls if payload.get("number") is not None]


@router.get("/repositories/{repository_id}/pulls", response_model=list[PullRequestOut])
async def list_pulls(
    repository_id: UUID,
    state: str = Query(default="open", pattern="^(open|closed|all)$"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[PullRequestOut]:
    return await _list_pulls(
        repository_id=repository_id,
        state=state,
        user=user,
        session=session,
    )


@router.get(
    "/workspaces/{workspace_id}/repositories/{repository_id}/pulls",
    response_model=list[PullRequestOut],
)
async def list_workspace_pulls(
    workspace_id: UUID,
    repository_id: UUID,
    state: str = Query(default="open", pattern="^(open|closed|all)$"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[PullRequestOut]:
    return await _list_pulls(
        repository_id=repository_id,
        state=state,
        user=user,
        session=session,
        expected_workspace_id=workspace_id,
    )


@router.post(
    "/workspaces/{workspace_id}/repositories",
    response_model=RepositoryOut,
    status_code=status.HTTP_201_CREATED,
)
async def connect_repository(
    payload: RepositoryCreate,
    ctx: WorkspaceContext = Depends(require_workspace_role("owner", "admin")),
    session: AsyncSession = Depends(get_session),
) -> RepositoryOut:
    installation = await session.scalar(
        select(GitHubInstallation).where(
            GitHubInstallation.workspace_id == ctx.workspace_id,
            GitHubInstallation.installation_id == payload.installation_id,
        )
    )
    if installation is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="installation is not linked to this workspace",
        )
    try:
        await verify_repository_in_installation(
            payload.installation_id, payload.github_repo_id, payload.full_name
        )
    except GitHubVerificationError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="repository is not accessible through this installation",
        ) from None
    duplicate = await session.scalar(
        select(Repository).where(
            Repository.workspace_id == ctx.workspace_id,
            Repository.github_repo_id == payload.github_repo_id,
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="repository already connected"
        )
    repository = Repository(
        workspace_id=ctx.workspace_id,
        github_repo_id=payload.github_repo_id,
        installation_id=payload.installation_id,
        full_name=payload.full_name,
        default_branch=payload.default_branch,
        status="indexing",
        ignore_patterns=payload.ignore_patterns,
        created_by=ctx.user.id,
    )
    session.add(repository)
    await session.flush()
    session.add(RepositoryWorkspace(repository_id=repository.id, workspace_id=ctx.workspace_id))
    await session.commit()
    await enqueue_index(repository.id)
    return RepositoryOut.model_validate(repository)


@router.post("/github/webhooks", status_code=status.HTTP_202_ACCEPTED)
async def webhook(
    request: Request,
    x_github_event: str | None = Header(default=None),
    x_hub_signature_256: str | None = Header(default=None),
) -> dict[str, str]:
    body = await request.body()
    if not verify_webhook(body, x_hub_signature_256 or "", get_settings().github_webhook_secret):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid signature")
    if not x_github_event:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="missing event")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="invalid payload"
        ) from None
    await handle_webhook(x_github_event, payload)
    return {"status": "accepted"}


@router.post(
    "/repositories/{repository_id}/pulls/{number}/review",
    response_model=MessageOut,
    status_code=status.HTTP_201_CREATED,
)
async def review_pull_request(
    repository_id: UUID,
    number: int,
    payload: ReviewRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MessageOut:
    if not get_settings().run_jobs_inline:
        try:
            message = await prepare_review_message(
                session,
                repository_id=repository_id,
                pr_number=number,
                asker_id=user.id,
                channel_id=payload.channel_id,
            )
        except ChannelError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from None
        await session.commit()
        workspace_id = message.workspace_id
        await publish_event(
            workspace_id,
            "channel",
            payload.channel_id,
            {
                "type": "message.created",
                "message": MessageOut.model_validate(message).model_dump(mode="json"),
            },
        )
        await enqueue_pr_review(
            repository_id=repository_id,
            pr_number=number,
            asker_id=user.id,
            channel_id=payload.channel_id,
            message_id=message.id,
        )
        return MessageOut.model_validate(message)

    sink: dict = {}
    parts: list[str] = []
    provider_name = "gemini"
    try:
        async for delta in review_pr(
            repository_id,
            number,
            user.id,
            payload.channel_id,
            sink=sink,
        ):
            parts.append(delta.text)
            provider_name = delta.provider
    except NoProviderKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from None
    except ChannelError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from None
    except ProviderError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="provider request failed"
        ) from None
    except httpx.HTTPError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="GitHub request failed"
        ) from None

    workspace_id = sink.get("workspace_id")
    hits = sink.get("hits", [])
    if workspace_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="repository not found")

    cleaned, citations = finalize_review("".join(parts), hits)
    await set_request_context(session, user_id=user.id, workspace_id=workspace_id)
    message = Message(
        workspace_id=workspace_id,
        channel_id=payload.channel_id,
        author_id=user.id,
        author_type="agent",
        client_id=None,
        body=cleaned,
        citations=[citation.__dict__ for citation in citations],
        status="complete",
    )
    session.add(message)
    session.add(
        UsageRecord(
            workspace_id=workspace_id,
            user_id=user.id,
            provider=provider_name,
            request_type="pr_review",
            input_tokens=sink.get("prompt_chars", 0) // 4,
            output_tokens=len(cleaned) // 4,
        )
    )
    await session.commit()
    await publish_event(
        workspace_id,
        "channel",
        payload.channel_id,
        {
            "type": "message.created",
            "message": MessageOut.model_validate(message).model_dump(mode="json"),
        },
    )
    return MessageOut.model_validate(message)
