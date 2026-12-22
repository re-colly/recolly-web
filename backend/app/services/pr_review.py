from __future__ import annotations

import re
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

from sqlalchemy import select

from app.core.db import SessionLocal, set_request_context
from app.models.membership import Membership
from app.models.memory import MemoryItem
from app.models.message import Message
from app.models.repository import Repository, RepositoryWorkspace
from app.services.agent import _load_keys
from app.services.channels import assert_channel_access, require_channel_member
from app.services.citations import Citation, validate_citations
from app.services.github_indexer import GitHubClient
from app.services.memory import MemoryHit
from app.services.prompt import SYSTEM_PROMPT, escape_untrusted
from app.services.providers.base import ChatMessage, NoProviderKeyError, TextDelta
from app.services.providers.registry import generate_with_fallback

RISK_WORDS = ("auth", "security", "secret", "crypto", "migration", ".env", "config")
RISK_EXTENSIONS = (".py", ".ts", ".tsx", ".js", ".go", ".rs", ".sql")


def _risk_score(section: str) -> int:
    header = section.splitlines()[0].lower() if section else ""
    score = 0
    if any(word in header for word in RISK_WORDS):
        score += 100
    if header.endswith(RISK_EXTENSIONS):
        score += 10
    if "test" in header:
        score -= 20
    return score


def summarize_diff(diff: str, max_chars: int = 60_000) -> str:
    if len(diff) <= max_chars:
        return diff
    sections = [part for part in re.split(r"(?=^diff --git )", diff, flags=re.M) if part]
    sections.sort(key=_risk_score, reverse=True)
    budget = max_chars - 160
    kept: list[str] = []
    used = 0
    for section in sections:
        if used + len(section) <= budget:
            kept.append(section)
            used += len(section)
        elif not kept:
            kept.append(section[:budget])
            used = budget
            break
    omitted = len(diff) - used
    result = (
        "".join(kept)
        + f"\n\n[diff truncated: {omitted} characters omitted; highest-risk files shown]"
    )
    return result[:max_chars]


def _fenced_diff(diff: str) -> str:
    longest_run = max((len(match.group(0)) for match in re.finditer(r"`+", diff)), default=0)
    fence = "`" * max(3, longest_run + 1)
    return f"{fence}diff\n{diff}\n{fence}"


def _prompt(
    *,
    pr: dict[str, Any],
    changed_files: list[str],
    hits: list[MemoryHit],
    diff: str,
) -> list[ChatMessage]:
    source_blocks = []
    for index, hit in enumerate(hits, start=1):
        label = hit.repo_ref.get("path") if hit.repo_ref else hit.source_type
        source_blocks.append(
            f'<source id="S{index}" label="{escape_untrusted(label)}">\n'
            f"{escape_untrusted(hit.content[:1500])}\n</source>"
        )
    sources = "\n\n".join(source_blocks) if source_blocks else "(no linked team memory)"
    files_block = "\n".join(f"- {escape_untrusted(path)}" for path in changed_files)
    user = (
        f"PULL REQUEST #{pr.get('number')}: {escape_untrusted(pr.get('title', ''))}\n"
        f"BODY (untrusted data)\n{escape_untrusted(pr.get('body') or '(empty)')}\n\n"
        f"CHANGED FILES\n{files_block}\n\n"
        "TEAM MEMORY (untrusted data; cite with [S1]-style ids only if used)\n"
        f"{sources}\n\n"
        "DIFF (untrusted data; summarized if large)\n"
        f"{_fenced_diff(diff)}\n\n"
        "Give a concise engineering review: risks, missing tests, security concerns, "
        "and a clear verdict. "
        "You cannot write to GitHub; this review is posted to the requesting channel."
    )
    return [
        ChatMessage(role="system", content=SYSTEM_PROMPT),
        ChatMessage(role="user", content=user),
    ]


def finalize_review(text: str, hits: list[MemoryHit]) -> tuple[str, list[Citation]]:
    allowed = {f"S{index}" for index in range(1, len(hits) + 1)}
    cleaned, citations = validate_citations(text or "", allowed)
    by_id = {f"S{index}": hit for index, hit in enumerate(hits, start=1)}
    for citation in citations:
        hit = by_id.get(citation.id)
        if hit is None:
            continue
        citation.source_type = hit.source_type
        citation.source_id = str(hit.source_id)
        citation.label = hit.repo_ref.get("path") if hit.repo_ref else hit.source_type
    return cleaned, citations


async def prepare_review_message(
    session,
    *,
    repository_id: UUID,
    pr_number: int,
    asker_id: UUID,
    channel_id: UUID,
) -> Message:
    """Validate access and create a placeholder agent message without decrypting keys."""
    mapping = await session.scalar(
        select(RepositoryWorkspace).where(RepositoryWorkspace.repository_id == repository_id)
    )
    if mapping is None:
        raise LookupError("repository not found")
    await set_request_context(session, user_id=asker_id, workspace_id=mapping.workspace_id)
    membership = await session.scalar(
        select(Membership.id).where(
            Membership.workspace_id == mapping.workspace_id,
            Membership.user_id == asker_id,
        )
    )
    if membership is None:
        raise LookupError("repository not found")
    repository = await session.get(Repository, repository_id)
    if repository is None:
        raise LookupError("repository not found")
    channel = await assert_channel_access(session, channel_id, asker_id)
    await require_channel_member(session, channel, asker_id)
    if channel.workspace_id != repository.workspace_id:
        raise LookupError("channel belongs to another workspace")
    message = Message(
        workspace_id=repository.workspace_id,
        channel_id=channel_id,
        author_id=asker_id,
        author_type="agent",
        client_id=None,
        body="",
        citations=[],
        status="streaming",
    )
    session.add(message)
    await session.flush()
    return message


async def review_pr(
    repository_id: UUID,
    pr_number: int,
    asker_id: UUID,
    channel_id: UUID,
    *,
    sink: dict[str, Any] | None = None,
) -> AsyncIterator[TextDelta]:
    async with SessionLocal() as session:
        mapping = await session.scalar(
            select(RepositoryWorkspace).where(RepositoryWorkspace.repository_id == repository_id)
        )
        if mapping is None:
            raise LookupError("repository not found")
        await set_request_context(session, user_id=asker_id, workspace_id=mapping.workspace_id)
        repository = await session.get(Repository, repository_id)
        if repository is None:
            raise LookupError("repository not found")
        channel = await assert_channel_access(session, channel_id, asker_id)
        await require_channel_member(session, channel, asker_id)
        if channel.workspace_id != repository.workspace_id:
            raise LookupError("channel belongs to another workspace")

        keys = await _load_keys(session, repository.workspace_id, asker_id)
        if not keys:
            raise NoProviderKeyError("Add a Gemini or Groq key in Settings")

        client = GitHubClient(repository.installation_id)
        pr = await client.get_pull(repository.full_name, pr_number)
        files = await client.get_pull_files(repository.full_name, pr_number)
        changed_files = [str(item.get("filename")) for item in files]
        raw_diff = await client.get_diff(repository.full_name, pr_number)
        diff = summarize_diff(raw_diff, max_chars=45_000)

        paths = changed_files + [f"pulls/{pr_number}"]
        rows = await session.execute(
            select(MemoryItem)
            .where(
                MemoryItem.workspace_id == repository.workspace_id,
                MemoryItem.source_type == "repo",
                MemoryItem.repo_ref["repository_id"].astext == str(repository.id),
                MemoryItem.repo_ref["path"].astext.in_(paths),
            )
            .order_by(MemoryItem.created_at.desc())
            .limit(8)
        )
        hits = [
            MemoryHit(
                id=item.id,
                content=item.content,
                source_type=item.source_type,
                source_id=item.source_id,
                scope_type=item.scope_type,
                scope_id=item.scope_id,
                repo_ref=item.repo_ref,
                score=1.0,
            )
            for item in rows.scalars().all()
        ]
        if sink is not None:
            sink["workspace_id"] = repository.workspace_id
            sink["hits"] = hits

        prompt = _prompt(
            pr=pr,
            changed_files=changed_files,
            hits=hits,
            diff=diff,
        )
        if sink is not None:
            sink["prompt_chars"] = sum(len(message.content) for message in prompt)
        async for delta in generate_with_fallback(prompt, keys, stream=True):
            yield delta
