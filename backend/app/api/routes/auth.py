from __future__ import annotations

import hmac

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.db import get_session
from app.core.redis import enforce_rate_limit
from app.core.security import hash_token
from app.models.user import User
from app.schemas.auth import LoginRequest, SignupRequest, TokenResponse, UserOut
from app.services.auth import (
    DuplicateEmailError,
    InvalidRefreshTokenError,
    authenticate_user,
    issue_access_token,
    issue_refresh_token,
    link_github_user,
    normalize_email,
    revoke_refresh_token,
    rotate_refresh_token,
    signup_user,
    upsert_github_user,
)
from app.services.github_oauth import (
    authorize_url,
    create_oauth_state,
    decode_oauth_state,
    exchange_code,
    fetch_github_user,
)

router = APIRouter(prefix="/auth", tags=["auth"])
REFRESH_COOKIE = "refresh_token"
GITHUB_STATE_COOKIE = "github_oauth_state"


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=raw_token,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        secure=settings.cookie_secure or settings.environment != "dev",
        samesite="strict",
        path="/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=REFRESH_COOKIE,
        path="/auth",
        httponly=True,
        secure=settings.cookie_secure or settings.environment != "dev",
        samesite="strict",
    )


async def _rate_limit_ip(request: Request) -> None:
    ip = request.client.host if request.client else "unknown"
    if not await enforce_rate_limit(f"rl:auth:ip:{ip}", limit=30, window_seconds=900):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="too many attempts"
        )


async def _rate_limit_email(email: str) -> None:
    email_hash = hash_token(normalize_email(email))
    if not await enforce_rate_limit(f"rl:auth:email:{email_hash}", limit=5, window_seconds=900):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="too many attempts"
        )


@router.post("/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def signup(
    payload: SignupRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    await _rate_limit_ip(request)
    try:
        user = await signup_user(
            session, str(payload.email), payload.password, payload.display_name
        )
    except DuplicateEmailError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="email already registered"
        ) from None
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="email already registered"
        ) from None
    refresh_raw = await issue_refresh_token(session, user)
    access = await issue_access_token(user)
    await session.commit()
    _set_refresh_cookie(response, refresh_raw)
    return TokenResponse(access_token=access, user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    await _rate_limit_ip(request)
    await _rate_limit_email(str(payload.email))
    user = await authenticate_user(session, str(payload.email), payload.password)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")
    refresh_raw = await issue_refresh_token(session, user)
    access = await issue_access_token(user)
    await session.commit()
    _set_refresh_cookie(response, refresh_raw)
    return TokenResponse(access_token=access, user=UserOut.model_validate(user))


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid refresh token"
        )
    try:
        user, new_raw = await rotate_refresh_token(session, raw)
    except InvalidRefreshTokenError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid refresh token"
        ) from None
    access = await issue_access_token(user)
    await session.commit()
    _set_refresh_cookie(response, new_raw)
    return TokenResponse(access_token=access, user=UserOut.model_validate(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> Response:
    raw = request.cookies.get(REFRESH_COOKIE)
    if raw:
        await revoke_refresh_token(session, raw)
        await session.commit()
    _clear_refresh_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)


def _set_state_cookie(response: Response, state: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=GITHUB_STATE_COOKIE,
        value=state,
        max_age=600,
        httponly=True,
        secure=settings.cookie_secure or settings.environment != "dev",
        samesite="lax",
        path="/auth/github",
    )


@router.get("/github", response_model=None)
async def github_start(response: Response, redirect: bool = False):
    state = create_oauth_state()
    if redirect:
        response = RedirectResponse(authorize_url(state), status_code=status.HTTP_303_SEE_OTHER)
    _set_state_cookie(response, state)
    return response if redirect else {"url": authorize_url(state)}


@router.post("/github/link")
async def github_link(response: Response, user: User = Depends(get_current_user)) -> dict[str, str]:
    """Start linking GitHub to the signed-in account; send the browser to the url."""
    state = create_oauth_state(link_user_id=user.id)
    _set_state_cookie(response, state)
    return {"url": authorize_url(state)}


@router.get("/github/callback")
async def github_callback(
    code: str,
    state: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    cookie_state = request.cookies.get(GITHUB_STATE_COOKIE)
    if not cookie_state or not hmac.compare_digest(cookie_state, state):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid state")
    try:
        link_user_id = decode_oauth_state(state)
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="invalid state"
        ) from None
    try:
        access_token = await exchange_code(code)
        github_user = await fetch_github_user(access_token)
        if link_user_id is not None:
            linked = await link_github_user(session, link_user_id, github_user)
            await session.commit()
            outcome = "linked" if linked else "taken"
            redirect = RedirectResponse(
                url=f"{get_settings().frontend_origin}/settings/account?github={outcome}",
                status_code=status.HTTP_303_SEE_OTHER,
            )
            redirect.delete_cookie(key=GITHUB_STATE_COOKIE, path="/auth/github")
            return redirect
        user = await upsert_github_user(session, github_user)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="GitHub sign-in failed"
        ) from None
    refresh_raw = await issue_refresh_token(session, user)
    await session.commit()
    redirect = RedirectResponse(
        url=get_settings().frontend_origin, status_code=status.HTTP_303_SEE_OTHER
    )
    _set_refresh_cookie(redirect, refresh_raw)
    redirect.delete_cookie(key=GITHUB_STATE_COOKIE, path="/auth/github")
    return redirect
