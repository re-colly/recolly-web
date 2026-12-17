from __future__ import annotations

import json
from uuid import UUID

import httpx
import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, get_current_user, require_workspace_role
from app.core.config import get_settings
from app.core.db import get_session, set_request_context
from app.models.membership import Membership
from app.models.message import Message
from app.models.repository import GitHubInstallation, Repository, RepositoryWorkspace
from app.models.user import User
from app.schemas.github import (
    GitHubCallbackOut,
    InstallUrlOut,
    RepositoryCreate,
    RepositoryOut,
    ReviewRequest,
)
from app.schemas.message import MessageOut
from app.services.channels import ChannelError
from app.services.citations import validate_citations
from app.services.events import publish_event
from app.services.github_app import (
    GitHubVerificationError,
    create_install_state,
    decode_install_state,
    install_url,
    verify_installation,
    verify_repository_in_installation,
    verify_webhook,
)
from app.services.github_indexer import handle_webhook
from app.services.pr_review import review_pr
from app.services.providers.base import NoProviderKeyError, ProviderError
from app.workers.indexer import enqueue_index

router = APIRouter(tags=["github"])


@router.get("/workspaces/{workspace_id}/github/install-url", response_model=InstallUrlOut)
async def get_install_url(
    ctx: WorkspaceContext = Depends(require_workspace_role("owner", "admin")),
) -> InstallUrlOut:
    state = create_install_state(workspace_id=str(ctx.workspace_id), user_id=str(ctx.user.id))
    return InstallUrlOut(url=install_url(state))


@router.get("/github/callback", response_model=GitHubCallbackOut)
async def callback(
    installation_id: int,
    state: str,
    session: AsyncSession = Depends(get_session),
) -> GitHubCallbackOut:
    try:
        claims = decode_install_state(state)
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="invalid state"
        ) from None
    workspace_id = UUID(claims["workspace_id"])
    user = await session.get(User, UUID(claims["user_id"]))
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
    await session.commit()
    return GitHubCallbackOut(workspace_id=workspace_id, installation_id=installation_id)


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
    return [RepositoryOut.model_validate(row) for row in rows.scalars().all()]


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
    sink: dict = {}
    parts: list[str] = []
    try:
        async for delta in review_pr(
            repository_id,
            number,
            user.id,
            payload.channel_id,
            sink=sink,
        ):
            parts.append(delta.text)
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

    allowed = {f"S{index}" for index in range(1, len(hits) + 1)}
    cleaned, citations = validate_citations("".join(parts), allowed)
    by_id = {f"S{index}": hit for index, hit in enumerate(hits, start=1)}
    for citation in citations:
        hit = by_id.get(citation.id)
        if hit is None:
            continue
        citation.source_type = hit.source_type
        citation.source_id = str(hit.source_id)
        citation.label = hit.repo_ref.get("path") if hit.repo_ref else hit.source_type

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
