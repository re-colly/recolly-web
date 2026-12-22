from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_session, set_request_context
from app.models.provider_key import ProviderKey
from app.models.user import User
from app.schemas.keys import KeyCreate, KeyOut
from app.services.key_vault import encrypt_key, validate_key

router = APIRouter(prefix="/me/keys", tags=["keys"])


def _out(row: ProviderKey) -> KeyOut:
    return KeyOut(
        id=row.id,
        provider=row.provider,
        tier=row.tier,
        masked="••••" + row.last4,
        created_at=row.created_at,
    )


@router.post("", response_model=KeyOut, status_code=status.HTTP_201_CREATED)
async def create(
    payload: KeyCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> KeyOut:
    if not await validate_key(payload.provider, payload.key):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="provider key could not be validated",
        )
    encrypted = encrypt_key(payload.key)
    await set_request_context(session, user_id=user.id)
    row = ProviderKey(
        workspace_id=None,
        owner_type="user",
        owner_id=user.id,
        provider=payload.provider,
        tier=payload.tier,
        ciphertext=encrypted.ciphertext,
        key_version=encrypted.key_version,
        last4=payload.key[-4:],
    )
    session.add(row)
    await session.commit()
    return _out(row)


@router.get("", response_model=list[KeyOut])
async def index(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[KeyOut]:
    await set_request_context(session, user_id=user.id)
    rows = await session.execute(
        select(ProviderKey)
        .where(ProviderKey.owner_type == "user", ProviderKey.owner_id == user.id)
        .order_by(ProviderKey.created_at)
    )
    return [_out(row) for row in rows.scalars().all()]


@router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def destroy(
    key_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    await set_request_context(session, user_id=user.id)
    row = await session.scalar(
        select(ProviderKey).where(
            ProviderKey.id == key_id,
            ProviderKey.owner_type == "user",
            ProviderKey.owner_id == user.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    await session.delete(row)
    await session.commit()
