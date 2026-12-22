from __future__ import annotations


async def test_signup_then_me(client, unique_email):
    response = await client.post(
        "/auth/signup", json={"email": unique_email, "password": "correct-horse-9"}
    )
    assert response.status_code == 201
    token = response.json()["access_token"]
    me = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == unique_email


async def test_duplicate_email_is_409(client, unique_email):
    payload = {"email": unique_email, "password": "correct-horse-9"}
    assert (await client.post("/auth/signup", json=payload)).status_code == 201
    assert (await client.post("/auth/signup", json=payload)).status_code == 409


async def test_bad_password_is_generic_401(client, unique_email):
    await client.post("/auth/signup", json={"email": unique_email, "password": "correct-horse-9"})
    response = await client.post(
        "/auth/login", json={"email": unique_email, "password": "wrong-password"}
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid credentials"


async def test_refresh_rotates_and_rejects_old_token(client, unique_email):
    await client.post("/auth/signup", json={"email": unique_email, "password": "correct-horse-9"})
    old = client.cookies.get("refresh_token")
    assert old
    refreshed = await client.post("/auth/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"]
    new = client.cookies.get("refresh_token")
    assert new and new != old

    client.cookies.set("refresh_token", old, path="/auth")
    rejected = await client.post("/auth/refresh")
    assert rejected.status_code == 401


async def test_logout_revokes_refresh_cookie(client, unique_email):
    await client.post("/auth/signup", json={"email": unique_email, "password": "correct-horse-9"})
    token = client.cookies.get("refresh_token")
    logout = await client.post("/auth/logout")
    assert logout.status_code == 204
    client.cookies.set("refresh_token", token, path="/auth")
    assert (await client.post("/auth/refresh")).status_code == 401


async def test_login_rate_limit(client, unique_email):
    await client.post("/auth/signup", json={"email": unique_email, "password": "correct-horse-9"})
    for _ in range(5):
        response = await client.post(
            "/auth/login", json={"email": unique_email, "password": "nope-nope"}
        )
        assert response.status_code == 401
    limited = await client.post(
        "/auth/login", json={"email": unique_email, "password": "nope-nope"}
    )
    assert limited.status_code == 429


async def test_expired_access_token_is_401(client):
    response = await client.get("/auth/me", headers={"Authorization": "Bearer not-a-token"})
    assert response.status_code == 401
