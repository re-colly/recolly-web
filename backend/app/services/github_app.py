from __future__ import annotations

import hashlib
import hmac
import logging
import time
from typing import Any

import httpx
import jwt

from app.core.config import get_settings

logger = logging.getLogger(__name__)

INSTALL_STATE_PURPOSE = "github_install"


class GitHubVerificationError(Exception):
    pass


class GitHubAppSetupError(RuntimeError):
    """This process is missing the GitHub App id or a usable private key."""


def github_app_configured(settings=None) -> bool:
    current = settings or get_settings()
    return bool(current.github_app_id and current.github_app_private_key)


def _verification_configured(settings) -> bool:
    if github_app_configured(settings):
        return True
    if settings.environment in {"dev", "test"}:
        return False
    raise GitHubVerificationError("GitHub App credentials are not configured")


def verify_webhook(body: bytes, signature: str, secret: str) -> bool:
    if not secret or not signature:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def _app_private_key() -> str:
    return get_settings().github_app_private_key.replace("\\n", "\n")


def app_jwt() -> str:
    settings = get_settings()
    if not settings.github_app_id or not settings.github_app_private_key:
        raise GitHubAppSetupError("GITHUB_APP_ID and GITHUB_APP_PRIVATE_KEY are required")
    now = int(time.time())
    try:
        return jwt.encode(
            {"iat": now - 60, "exp": now + 540, "iss": settings.github_app_id},
            _app_private_key(),
            algorithm="RS256",
        )
    except (jwt.PyJWTError, TypeError, ValueError):
        raise GitHubAppSetupError("GITHUB_APP_PRIVATE_KEY is not a valid key") from None


def create_install_state(*, workspace_id: str, user_id: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "workspace_id": workspace_id,
            "user_id": user_id,
            "purpose": INSTALL_STATE_PURPOSE,
            "iat": now,
            "exp": now + 600,
        },
        get_settings().jwt_secret,
        algorithm="HS256",
    )


def decode_install_state(state: str) -> dict[str, str]:
    payload = jwt.decode(state, get_settings().jwt_secret, algorithms=["HS256"])
    if payload.get("purpose") != INSTALL_STATE_PURPOSE:
        raise jwt.InvalidTokenError("wrong state purpose")
    return {
        "workspace_id": str(payload["workspace_id"]),
        "user_id": str(payload["user_id"]),
    }


def install_url(state: str) -> str:
    return f"https://github.com/apps/{get_settings().github_app_slug}/installations/new?state={state}"


async def installation_token(installation_id: int) -> str:
    settings = get_settings()
    headers = {
        "Authorization": f"Bearer {app_jwt()}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.post(
            f"{settings.github_api_base_url}/app/installations/{installation_id}/access_tokens",
            headers=headers,
            json={
                "permissions": {
                    "contents": "read",
                    "metadata": "read",
                    "pull_requests": "read",
                    "issues": "read",
                }
            },
        )
    response.raise_for_status()
    return str(response.json()["token"])


async def verify_installation(installation_id: int) -> None:
    """Fail closed unless the installation is visible to the configured GitHub App."""
    settings = get_settings()
    if not _verification_configured(settings):
        return
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.get(
                f"{settings.github_api_base_url.rstrip('/')}/app/installations/{installation_id}",
                headers={
                    "Authorization": f"Bearer {app_jwt()}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
        response.raise_for_status()
    except (httpx.HTTPError, RuntimeError) as exc:
        raise GitHubVerificationError("could not verify GitHub installation") from exc


async def uninstall_app(installation_id: int) -> bool:
    """Uninstall the app from GitHub, which ends its access. False if GitHub didn't do it."""
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.delete(
                f"{settings.github_api_base_url.rstrip('/')}/app/installations/{installation_id}",
                headers={
                    "Authorization": f"Bearer {app_jwt()}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
        if response.status_code != 404:  # 404: it was already uninstalled
            response.raise_for_status()
    except (httpx.HTTPError, GitHubAppSetupError):
        logger.warning("could not uninstall installation %s", installation_id, exc_info=True)
        return False
    return True


async def list_installation_repositories(installation_id: int) -> list[dict[str, Any]]:
    """List repositories the admin selected on the GitHub App install page."""
    if not github_app_configured():
        return []
    settings = get_settings()
    token = await installation_token(installation_id)
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    repositories: list[dict[str, Any]] = []
    page = 1
    async with httpx.AsyncClient(timeout=30.0) as client:
        while True:
            response = await client.get(
                f"{settings.github_api_base_url.rstrip('/')}/installation/repositories",
                params={"per_page": "100", "page": str(page)},
                headers=headers,
            )
            response.raise_for_status()
            payload = response.json()
            items = list(payload.get("repositories", []))
            repositories.extend(items)
            if len(items) < 100:
                break
            page += 1
    return repositories


async def verify_repository_in_installation(
    installation_id: int, github_repo_id: int, full_name: str
) -> None:
    """Ensure a requested repository is actually accessible to the installation."""
    settings = get_settings()
    if not _verification_configured(settings):
        return
    try:
        token = await installation_token(installation_id)
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.get(
                f"{settings.github_api_base_url.rstrip('/')}/repos/{full_name}",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
        response.raise_for_status()
        payload = response.json()
        if int(payload.get("id", -1)) != int(github_repo_id):
            raise GitHubVerificationError("repository does not match GitHub repository")
    except GitHubVerificationError:
        raise
    except (httpx.HTTPError, RuntimeError, TypeError, ValueError) as exc:
        raise GitHubVerificationError("could not verify GitHub repository") from exc
