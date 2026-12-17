from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import httpx
from sqlalchemy import func, select

from app.models.user import User
from app.services.github_oauth import fetch_github_user


def _state_from_url(url: str) -> str:
    return parse_qs(urlparse(url).query)["state"][0]


async def test_github_signup_creates_user_and_session(client, session, monkeypatch):
    started = await client.get("/auth/github")
    assert started.status_code == 200
    state = _state_from_url(started.json()["url"])

    async def fake_exchange(code: str) -> str:
        return "gh-token"

    async def fake_user(token: str) -> dict:
        return {"id": 4242, "login": "octocat", "email": "octo@example.com"}

    monkeypatch.setattr("app.api.routes.auth.exchange_code", fake_exchange)
    monkeypatch.setattr("app.api.routes.auth.fetch_github_user", fake_user)

    callback = await client.get(
        f"/auth/github/callback?code=abc&state={state}", follow_redirects=False
    )
    assert callback.status_code == 303
    assert callback.headers["location"] == "http://localhost:3000"

    refreshed = await client.post("/auth/refresh")
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["user"]["email"] == "octo@example.com"
    assert refreshed.json()["user"]["github_login"] == "octocat"

    user = await session.scalar(select(User).where(User.github_user_id == "4242"))
    assert user is not None
    assert user.github_login == "octocat"


async def test_github_callback_links_existing_email_account(client, session, monkeypatch):
    existing = User(email="link@example.com", password_hash="x")
    session.add(existing)
    await session.commit()

    started = await client.get("/auth/github")
    state = _state_from_url(started.json()["url"])

    async def fake_exchange(code: str) -> str:
        return "gh-token"

    async def fake_user(token: str) -> dict:
        return {"id": 5555, "login": "linked", "email": "link@example.com"}

    monkeypatch.setattr("app.api.routes.auth.exchange_code", fake_exchange)
    monkeypatch.setattr("app.api.routes.auth.fetch_github_user", fake_user)
    callback = await client.get(
        f"/auth/github/callback?code=abc&state={state}", follow_redirects=False
    )
    assert callback.status_code == 303
    count = await session.scalar(select(func.count()).select_from(User))
    assert count == 1
    await session.refresh(existing)
    assert existing.github_user_id == "5555"


async def test_github_callback_rejects_state_mismatch(client):
    response = await client.get(
        "/auth/github/callback?code=abc&state=not-the-cookie", follow_redirects=False
    )
    assert response.status_code == 400


async def test_github_callback_requires_verified_email(client, monkeypatch):
    started = await client.get("/auth/github")
    state = _state_from_url(started.json()["url"])

    async def fake_exchange(code: str) -> str:
        return "gh-token"

    async def fake_user(token: str) -> dict:
        return {"id": 6666, "login": "no-email", "email": None}

    monkeypatch.setattr("app.api.routes.auth.exchange_code", fake_exchange)
    monkeypatch.setattr("app.api.routes.auth.fetch_github_user", fake_user)
    callback = await client.get(
        f"/auth/github/callback?code=abc&state={state}", follow_redirects=False
    )
    assert callback.status_code == 400


async def test_fetch_github_user_only_uses_verified_emails(respx_mock):
    respx_mock.get("https://api.github.com/user").mock(
        return_value=httpx.Response(
            200,
            json={"id": 7, "login": "octo", "email": "public@example.com"},
        )
    )
    respx_mock.get("https://api.github.com/user/emails").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"email": "public@example.com", "primary": True, "verified": False},
                {"email": "verified@example.com", "primary": False, "verified": True},
            ],
        )
    )

    user = await fetch_github_user("token")

    assert user["email"] == "verified@example.com"


async def test_fetch_github_user_returns_none_without_verified_email(respx_mock):
    respx_mock.get("https://api.github.com/user").mock(
        return_value=httpx.Response(
            200,
            json={"id": 8, "login": "octo", "email": "public@example.com"},
        )
    )
    respx_mock.get("https://api.github.com/user/emails").mock(
        return_value=httpx.Response(
            200,
            json=[{"email": "public@example.com", "primary": True, "verified": False}],
        )
    )

    user = await fetch_github_user("token")

    assert user["email"] is None
