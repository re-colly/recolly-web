from __future__ import annotations

import secrets
import time
from typing import Any
from uuid import UUID

import httpx
import jwt

from app.core.config import get_settings

GITHUB_OAUTH_PURPOSE = "github_oauth"


def create_oauth_state(link_user_id: UUID | None = None) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "purpose": GITHUB_OAUTH_PURPOSE,
            "nonce": secrets.token_urlsafe(16),
            "iat": now,
            "exp": now + 600,
            **({"link_user_id": str(link_user_id)} if link_user_id else {}),
        },
        get_settings().jwt_secret,
        algorithm="HS256",
    )


def decode_oauth_state(state: str) -> UUID | None:
    """Return the account to link GitHub to, or None for a normal sign-in."""
    payload = jwt.decode(state, get_settings().jwt_secret, algorithms=["HS256"])
    if payload.get("purpose") != GITHUB_OAUTH_PURPOSE:
        raise jwt.InvalidTokenError("wrong state purpose")
    link_user_id = payload.get("link_user_id")
    return UUID(link_user_id) if link_user_id else None


def authorize_url(state: str) -> str:
    settings = get_settings()
    params = httpx.QueryParams(
        {
            "client_id": settings.github_client_id,
            "redirect_uri": settings.github_oauth_redirect_url,
            "scope": "read:user user:email",
            "state": state,
        }
    )
    return f"https://github.com/login/oauth/authorize?{params}"


async def exchange_code(code: str) -> str:
    settings = get_settings()
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            "https://github.com/login/oauth/access_token",
            data={
                "client_id": settings.github_client_id,
                "client_secret": settings.github_client_secret,
                "code": code,
                "redirect_uri": settings.github_oauth_redirect_url,
            },
            headers={"Accept": "application/json"},
        )
    response.raise_for_status()
    payload = response.json()
    if "access_token" not in payload:
        raise ValueError("GitHub did not return an access token")
    return str(payload["access_token"])


async def fetch_github_user(access_token: str) -> dict[str, Any]:
    settings = get_settings()
    base = settings.github_api_base_url.rstrip("/")
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        user_response = await client.get(f"{base}/user", headers=headers)
        user_response.raise_for_status()
        user = dict(user_response.json())
        emails_response = await client.get(f"{base}/user/emails", headers=headers)
        user["email"] = None
        if emails_response.status_code < 300:
            emails = emails_response.json()
            verified = [item for item in emails if item.get("verified")]
            primary = [item for item in verified if item.get("primary")]
            chosen = primary[0] if primary else (verified[0] if verified else None)
            if chosen is not None:
                user["email"] = chosen["email"]
    return user
