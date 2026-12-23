from __future__ import annotations

import asyncio
import base64
import fnmatch
import hashlib
import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import SessionLocal, engine, set_request_context
from app.models.memory import MemoryItem
from app.models.repository import (
    GitHubInstallation,
    RepoDocument,
    Repository,
    RepositoryWorkspace,
)
from app.models.workspace import Workspace
from app.services.chunking import MemoryChunk, chunk_symbols
from app.services.github_app import (
    GitHubAppSetupError,
    installation_token,
    list_installation_repositories,
)
from app.services.memory import index_memory
from app.services.providers.base import NoProviderKeyError, ProviderError
from app.services.redaction import redact_secrets
from app.services.repositories import (
    add_installation_repositories,
    remove_installation_repositories,
)

logger = logging.getLogger(__name__)

DEFAULT_IGNORES = [
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "id_rsa*",
    "id_ed25519*",
    "*.lock",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "uv.lock",
    "poetry.lock",
    "Cargo.lock",
    "go.sum",
    "node_modules/",
    "dist/",
    "build/",
    ".next/",
    ".git/",
    "__pycache__/",
    ".venv/",
    "venv/",
    "coverage/",
    "*.min.js",
    "*.map",
]
BINARY_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".pdf",
    ".zip",
    ".gz",
    ".tar",
    ".whl",
    ".so",
    ".dll",
    ".dylib",
    ".exe",
    ".bin",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".mp3",
    ".mp4",
    ".mov",
    ".avi",
    ".sqlite",
    ".db",
}
MAX_FILE_BYTES = 1_000_000
FILES_AT_ONCE = 10
# Changed files are asked for on the newest pull requests only, one GitHub call each.
PULLS_WITH_FILES = 50
FILES_LISTED = 40


@dataclass
class RepoEntry:
    path: str
    sha: str
    size: int = 0
    type: str = "blob"


class GitHubClient:
    def __init__(self, installation_id: int) -> None:
        self.installation_id = installation_id
        self._token: str | None = None

    async def token(self) -> str:
        if self._token is None:
            self._token = await installation_token(self.installation_id)
        return self._token

    async def get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        accept: str = "application/vnd.github+json",
    ) -> httpx.Response:
        settings = get_settings()
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.get(
                f"{settings.github_api_base_url}{path}",
                params=params,
                headers={
                    "Authorization": f"Bearer {await self.token()}",
                    "Accept": accept,
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
        response.raise_for_status()
        return response

    async def get_pull(self, full_name: str, number: int) -> dict[str, Any]:
        response = await self.get(f"/repos/{full_name}/pulls/{number}")
        return dict(response.json())

    async def get_pull_files(self, full_name: str, number: int) -> list[dict[str, Any]]:
        response = await self.get(f"/repos/{full_name}/pulls/{number}/files", {"per_page": "100"})
        return list(response.json())

    async def get_diff(self, full_name: str, number: int) -> str:
        response = await self.get(
            f"/repos/{full_name}/pulls/{number}",
            accept="application/vnd.github.v3.diff",
        )
        return response.text

    async def get_branch_sha(self, full_name: str, branch: str) -> str:
        response = await self.get(f"/repos/{full_name}/branches/{quote(branch, safe='')}")
        return str(response.json()["commit"]["sha"])

    async def get_tree(self, full_name: str, ref: str) -> list[RepoEntry]:
        response = await self.get(f"/repos/{full_name}/git/trees/{ref}", {"recursive": "1"})
        return [
            RepoEntry(
                path=item["path"],
                sha=item.get("sha", ""),
                size=int(item.get("size") or 0),
                type=item.get("type", "blob"),
            )
            for item in response.json().get("tree", [])
        ]

    async def get_text(self, full_name: str, path: str, ref: str) -> str | None:
        response = await self.get(
            f"/repos/{full_name}/contents/{quote(path, safe='/')}", {"ref": ref}
        )
        payload = response.json()
        if payload.get("encoding") != "base64" or "content" not in payload:
            return None
        return base64.b64decode(payload["content"]).decode("utf-8", errors="replace")

    async def list_issues(self, full_name: str) -> list[dict[str, Any]]:
        response = await self.get(f"/repos/{full_name}/issues", {"state": "all", "per_page": "100"})
        return [item for item in response.json() if "pull_request" not in item]

    async def list_pulls(self, full_name: str, state: str = "all") -> list[dict[str, Any]]:
        response = await self.get(f"/repos/{full_name}/pulls", {"state": state, "per_page": "100"})
        return list(response.json())

    async def list_commits(self, full_name: str, ref: str) -> list[dict[str, Any]]:
        response = await self.get(f"/repos/{full_name}/commits", {"sha": ref, "per_page": "50"})
        return list(response.json())


def parse_gitignore(text: str) -> list[str]:
    patterns: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("!"):
            continue
        patterns.append(line.lstrip("/"))
    return patterns


def _matches(path: str, pattern: str) -> bool:
    basename = path.rsplit("/", 1)[-1]
    if pattern.endswith("/"):
        prefix = pattern.rstrip("/")
        return path == prefix or path.startswith(prefix + "/")
    return fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(basename, pattern)


def should_index(
    path: str,
    *,
    size: int = 0,
    ignore_patterns: list[str] | None = None,
) -> bool:
    if size > MAX_FILE_BYTES:
        return False
    suffix = "." + path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""
    if suffix in BINARY_EXTENSIONS:
        return False
    for pattern in [*DEFAULT_IGNORES, *(ignore_patterns or [])]:
        if _matches(path, pattern):
            return False
    return True


def _pull_status(pull: dict[str, Any]) -> tuple[str | None, str]:
    """The pull request's latest dated event, and a line that says it, such as
    "Merged on 2026-12-23T20:03:13Z by octocat"."""
    author = (pull.get("user") or {}).get("login") or "unknown"
    if pull.get("merged_at"):
        when, verb = pull["merged_at"], "Merged"
    elif pull.get("closed_at"):
        when, verb = pull["closed_at"], "Closed without merging"
    else:
        when, verb = pull.get("updated_at") or pull.get("created_at"), "Open, last updated"
    line = f"{verb} on {when}" if when else verb
    return when, f"{line}. Opened by {author}."


async def _pull_files(
    session: AsyncSession,
    client: GitHubClient,
    repository: Repository,
    pull: dict[str, Any],
    *,
    path: str,
    fetch: bool,
) -> list[str]:
    """The paths a pull request changed. A pull request that hasn't changed since the last
    read keeps the list it had, so a read asks GitHub only about new or updated ones."""
    existing = await session.scalar(
        select(RepoDocument).where(
            RepoDocument.repository_id == repository.id,
            RepoDocument.kind == "pull",
            RepoDocument.path == path,
        )
    )
    saved = (existing.metadata_json or {}) if existing is not None else {}
    if "files" in saved and saved.get("updated_at") == pull.get("updated_at"):
        return list(saved["files"])
    if not fetch:
        return list(saved.get("files") or [])
    try:
        changed = await client.get_pull_files(repository.full_name, pull["number"])
    except Exception:  # a missing list must not stop the rest of the read
        logger.warning("could not list files of %s#%s", repository.full_name, pull["number"])
        return list(saved.get("files") or [])
    return [item["filename"] for item in changed if item.get("filename")]


def _files_text(files: list[str]) -> tuple[str, str]:
    """A one-line summary such as "Changed 3 files in backend/, frontend/." and the list."""
    if not files:
        return "", ""
    areas = sorted({f"{name.split('/', 1)[0]}/" if "/" in name else name for name in files})
    noun = "file" if len(files) == 1 else "files"
    summary = f"Changed {len(files)} {noun} in {', '.join(areas[:6])}."
    shown = files[:FILES_LISTED]
    more = f"\n- and {len(files) - len(shown)} more" if len(files) > len(shown) else ""
    return summary, "\n\nChanged files:\n" + "\n".join(f"- {name}" for name in shown) + more


def _doc_hash(content: str) -> str:
    return hashlib.sha256(content.encode()).hexdigest()


async def _upsert_document(
    session: AsyncSession,
    *,
    repository: Repository,
    kind: str,
    path: str,
    sha: str,
    content: str,
    metadata: dict[str, Any] | None = None,
    embedded: set[UUID],
) -> tuple[RepoDocument, bool]:
    """Save a document. True means that its memory still has to be written.

    ``embedded`` holds the documents that already have embeddings. Others are written again,
    so a repository read without a working AI key gets them once there is one.
    """
    existing = await session.scalar(
        select(RepoDocument).where(
            RepoDocument.repository_id == repository.id,
            RepoDocument.kind == kind,
            RepoDocument.path == path,
        )
    )
    content_hash = _doc_hash(content)
    if existing is not None:
        if existing.content_hash == content_hash and existing.id in embedded:
            return existing, False
        await session.execute(
            delete(MemoryItem).where(
                MemoryItem.source_type == "repo", MemoryItem.source_id == existing.id
            )
        )
        existing.sha = sha
        existing.content_hash = content_hash
        existing.content = content
        existing.metadata_json = metadata or {}
        await session.flush()
        return existing, True
    document = RepoDocument(
        workspace_id=repository.workspace_id,
        repository_id=repository.id,
        kind=kind,
        path=path,
        sha=sha,
        content_hash=content_hash,
        content=content,
        metadata_json=metadata or {},
    )
    session.add(document)
    await session.flush()
    return document, True


async def _embedded_documents(session: AsyncSession, repository_id: UUID) -> set[UUID]:
    return set(
        await session.scalars(
            select(RepoDocument.id).where(
                RepoDocument.repository_id == repository_id,
                select(MemoryItem.id)
                .where(
                    MemoryItem.source_type == "repo",
                    MemoryItem.source_id == RepoDocument.id,
                    MemoryItem.embedding.is_not(None),
                )
                .exists(),
            )
        )
    )


async def index_repository(repository_id: UUID) -> None:
    """Read a repository. Reads of the same one take turns, so they never clash."""
    lock_key = int.from_bytes(repository_id.bytes[:8], "big", signed=True)
    # Postgres drops this lock by itself if the process stops.
    async with engine.connect() as connection:
        lock = await connection.execution_options(isolation_level="AUTOCOMMIT")
        await lock.execute(select(func.pg_advisory_lock(lock_key)))
        try:
            await _read_repository(repository_id)
        finally:
            await lock.execute(select(func.pg_advisory_unlock(lock_key)))


def _failed_status(exc: Exception) -> str:
    """Say who can fix a failed read. The app explains each status to the team."""
    if isinstance(exc, GitHubAppSetupError):
        return "failed_setup"
    if isinstance(exc, httpx.HTTPStatusError):
        # GitHub turned down the app itself (401) or its access to the repository (403, 404).
        code = exc.response.status_code
        return {401: "failed_setup", 403: "failed_access", 404: "failed_access"}.get(code, "failed")
    return "failed"


async def _read_repository(repository_id: UUID) -> None:
    async with SessionLocal() as session:
        mapping = await session.scalar(
            select(RepositoryWorkspace).where(RepositoryWorkspace.repository_id == repository_id)
        )
        if mapping is None:
            logger.warning("repository %s has no workspace mapping", repository_id)
            return
        workspace_id = mapping.workspace_id
        await set_request_context(session, workspace_id=workspace_id)
        repository = await session.get(Repository, repository_id)
        if repository is None:
            return
        workspace = await session.get(Workspace, workspace_id)
        owner_id = repository.created_by or (workspace.owner_id if workspace else None)
        if owner_id is None:
            logger.warning("repository %s has no owner for indexing", repository_id)
            return
        await set_request_context(session, user_id=owner_id, workspace_id=workspace_id)

        async def save_progress() -> None:
            # A restart then continues from here. The access settings end with each transaction.
            await session.commit()
            await set_request_context(session, user_id=owner_id, workspace_id=workspace_id)

        client = GitHubClient(repository.installation_id)
        seen: set[tuple[str, str]] = set()
        try:
            repository.status = "indexing"
            await save_progress()
            embedded = await _embedded_documents(session, repository.id)
            known_files = {
                document.path: document.sha
                for document in await session.scalars(
                    select(RepoDocument).where(
                        RepoDocument.repository_id == repository.id,
                        RepoDocument.kind == "file",
                    )
                )
                if document.id in embedded
            }
            ref_sha = await client.get_branch_sha(repository.full_name, repository.default_branch)
            tree = await client.get_tree(repository.full_name, ref_sha)
            ignore_patterns = list(repository.ignore_patterns or [])
            gitignore = next((entry for entry in tree if entry.path == ".gitignore"), None)
            if gitignore is not None:
                text = await client.get_text(repository.full_name, ".gitignore", ref_sha)
                if text:
                    ignore_patterns.extend(parse_gitignore(text))

            to_read: list[RepoEntry] = []
            for entry in tree:
                if entry.type != "blob" or not should_index(
                    entry.path, size=entry.size, ignore_patterns=ignore_patterns
                ):
                    continue
                if known_files.get(entry.path) == entry.sha:
                    seen.add(("file", entry.path))
                else:
                    to_read.append(entry)

            for start in range(0, len(to_read), FILES_AT_ONCE):
                batch = to_read[start : start + FILES_AT_ONCE]
                texts = await asyncio.gather(
                    *(client.get_text(repository.full_name, entry.path, ref_sha) for entry in batch)
                )
                for entry, text in zip(batch, texts, strict=True):
                    if text is None or "\x00" in text:
                        continue
                    redacted = redact_secrets(text).text
                    document, changed = await _upsert_document(
                        session,
                        repository=repository,
                        kind="file",
                        path=entry.path,
                        sha=entry.sha,
                        content=redacted,
                        metadata={"size": entry.size},
                        embedded=embedded,
                    )
                    seen.add(("file", entry.path))
                    if not changed:
                        continue
                    chunks = chunk_symbols(redacted, path=entry.path)
                    await _index_chunks(
                        session,
                        repository,
                        document,
                        chunks,
                        owner_id,
                        extra_ref={"commit_sha": ref_sha},
                    )
                await save_progress()

            for issue in await client.list_issues(repository.full_name):
                path = f"issues/{issue['number']}"
                raw_content = f"# {issue.get('title', '')}\n\n{issue.get('body') or ''}".strip()
                content = redact_secrets(raw_content).text
                document, changed = await _upsert_document(
                    session,
                    repository=repository,
                    kind="issue",
                    path=path,
                    sha=_doc_hash(content),
                    content=content,
                    metadata={"number": issue["number"], "state": issue.get("state")},
                    embedded=embedded,
                )
                seen.add(("issue", path))
                if changed:
                    await _index_chunks(
                        session,
                        repository,
                        document,
                        [MemoryChunk(content=content, repo_ref={"path": path})],
                        owner_id,
                        extra_ref={"issue_number": issue["number"]},
                    )

            await save_progress()
            pulls = await client.list_pulls(repository.full_name)
            for position, pull in enumerate(pulls):
                path = f"pulls/{pull['number']}"
                happened_at, status = _pull_status(pull)
                files = await _pull_files(
                    session,
                    client,
                    repository,
                    pull,
                    path=path,
                    fetch=position < PULLS_WITH_FILES,
                )
                summary, file_list = _files_text(files)
                if summary:
                    status = f"{status} {summary}"
                raw_content = (
                    f"# {pull.get('title', '')}\n{status}\n\n{pull.get('body') or ''}{file_list}"
                ).strip()
                content = redact_secrets(raw_content).text
                document, changed = await _upsert_document(
                    session,
                    repository=repository,
                    kind="pull",
                    path=path,
                    sha=_doc_hash(content),
                    content=content,
                    metadata={
                        "number": pull["number"],
                        "state": pull.get("state"),
                        "at": happened_at,
                        "updated_at": pull.get("updated_at"),
                        "files": files,
                    },
                    embedded=embedded,
                )
                seen.add(("pull", path))
                if changed:
                    head = pull.get("head")
                    head_sha = head.get("sha") if isinstance(head, dict) else None
                    extra_ref: dict[str, Any] = {"pr_number": pull["number"]}
                    if head_sha:
                        extra_ref["commit_sha"] = str(head_sha)
                    await _index_chunks(
                        session,
                        repository,
                        document,
                        [MemoryChunk(content=content, repo_ref={"path": path})],
                        owner_id,
                        extra_ref=extra_ref,
                    )

            await save_progress()
            commits = await client.list_commits(repository.full_name, ref_sha)
            for commit in commits:
                sha = commit.get("sha", "")
                path = f"commits/{sha[:12]}"
                details = commit.get("commit") or {}
                author = details.get("author") or {}
                committed_at = author.get("date")
                header = f"Commit by {author.get('name') or 'unknown'}"
                if committed_at:
                    header += f" on {committed_at}"
                content = redact_secrets(f"{header}\n\n{details.get('message', '')}").text
                document, changed = await _upsert_document(
                    session,
                    repository=repository,
                    kind="commit",
                    path=path,
                    sha=sha,
                    content=content,
                    metadata={"sha": sha, "at": committed_at},
                    embedded=embedded,
                )
                seen.add(("commit", path))
                if changed:
                    await _index_chunks(
                        session,
                        repository,
                        document,
                        [MemoryChunk(content=content, repo_ref={"path": path})],
                        owner_id,
                        extra_ref={"commit_sha": sha},
                    )

            existing = (
                (
                    await session.execute(
                        select(RepoDocument).where(RepoDocument.repository_id == repository.id)
                    )
                )
                .scalars()
                .all()
            )
            for document in existing:
                if (document.kind, document.path) in seen:
                    continue
                await session.execute(
                    delete(MemoryItem).where(
                        MemoryItem.source_type == "repo",
                        MemoryItem.source_id == document.id,
                    )
                )
                await session.delete(document)

            repository.last_indexed_sha = (
                commits[0].get("sha") if commits else repository.last_indexed_sha
            )
            repository.status = "indexed"
            await session.commit()
        except Exception as exc:
            logger.exception("repository indexing failed")
            await session.rollback()
            await set_request_context(session, workspace_id=workspace_id)
            repository = await session.get(Repository, repository_id)
            if repository is not None:
                repository.status = _failed_status(exc)
                await session.commit()


async def _index_chunks(
    session: AsyncSession,
    repository: Repository,
    document: RepoDocument,
    chunks: list[MemoryChunk],
    owner_id: UUID,
    *,
    extra_ref: dict[str, Any] | None = None,
) -> None:
    if not chunks:
        return
    base_ref: dict[str, Any] = {
        "repository_id": str(repository.id),
        "repository": repository.full_name,
        "path": document.path,
        "document_kind": document.kind,
    }
    if document.kind in {"issue", "pull"}:
        number = document.metadata_json.get("number")
        if number is not None:
            base_ref["issue_number" if document.kind == "issue" else "pr_number"] = number
    if document.kind == "commit":
        base_ref["commit_sha"] = document.sha
    if extra_ref:
        base_ref.update(extra_ref)
    prepared = [
        MemoryChunk(
            content=chunk.content,
            repo_ref={**base_ref, **(chunk.repo_ref or {})},
        )
        for chunk in chunks
    ]
    target: dict[str, Any] = {
        "workspace_id": repository.workspace_id,
        "scope_type": "workspace",
        "scope_id": repository.workspace_id,
        "source_type": "repo",
        "source_id": document.id,
        "author_id": owner_id,
    }
    try:
        await index_memory(session, prepared, **target)
    except (NoProviderKeyError, ProviderError, httpx.HTTPError):
        # Keyword search still finds these. The next read tries the embeddings again.
        logger.warning("no embeddings for repository document %s", document.id)
        await index_memory(session, prepared, embeddings=[None] * len(prepared), **target)


async def _follow_installation(
    session: AsyncSession, link: GitHubInstallation, event: str, payload: dict[str, Any]
) -> None:
    """Apply an uninstall, or a change to the picked repositories, made on GitHub."""
    from app.workers.indexer import enqueue_index

    target = {"workspace_id": link.workspace_id, "installation_id": link.installation_id}
    to_read: list[UUID] = []
    if event == "installation":
        if payload.get("action") != "deleted":
            return
        await remove_installation_repositories(session, **target)
        await session.delete(link)
    else:
        removed = {int(item["id"]) for item in payload.get("repositories_removed") or []}
        await remove_installation_repositories(session, only=removed, **target)
        added = {int(item["id"]) for item in payload.get("repositories_added") or []}
        if added:
            # The event leaves out the default branch, so ask GitHub for the full details.
            try:
                selected = await list_installation_repositories(link.installation_id)
            except (httpx.HTTPError, RuntimeError):
                logger.warning("could not list added repositories", exc_info=True)
                selected = []
            to_read = await add_installation_repositories(
                session,
                selected=[item for item in selected if item.get("id") in added],
                created_by=None,
                **target,
            )
    await session.commit()
    for repository_id in to_read:
        await enqueue_index(repository_id)


async def handle_webhook(event: str, payload: dict[str, Any]) -> None:
    installation = payload.get("installation") or {}
    installation_id = installation.get("id")
    if installation_id is None:
        return
    async with SessionLocal() as session:
        link = await session.scalar(
            select(GitHubInstallation).where(
                GitHubInstallation.installation_id == int(installation_id)
            )
        )
        if link is None:
            return
        await set_request_context(session, workspace_id=link.workspace_id)
        if event in {"installation", "installation_repositories"}:
            await _follow_installation(session, link, event, payload)
            return
        repository_data = payload.get("repository") or {}
        if not repository_data and event == "pull_request":
            repository_data = (payload.get("pull_request") or {}).get("base", {}).get("repo", {})
        github_repo_id = repository_data.get("id")
        if github_repo_id is None:
            return
        repository = await session.scalar(
            select(Repository).where(
                Repository.workspace_id == link.workspace_id,
                Repository.github_repo_id == int(github_repo_id),
            )
        )
        if repository is None:
            return
        if event == "push":
            repository.status = "indexing"
        await session.commit()
        from app.workers.indexer import enqueue_index

        await enqueue_index(repository.id)
