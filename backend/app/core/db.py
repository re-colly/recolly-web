from collections.abc import AsyncIterator
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

settings = get_settings()

engine = create_async_engine(settings.app_database_url, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def set_request_context(
    session: AsyncSession,
    *,
    user_id: UUID,
    workspace_id: UUID | None = None,
    invite_token_hash: str | None = None,
) -> None:
    """Set transaction-local settings used by PostgreSQL RLS policies."""
    await session.execute(
        text("SELECT set_config('app.user_id', :value, true)"),
        {"value": str(user_id)},
    )
    if workspace_id is not None:
        await session.execute(
            text("SELECT set_config('app.workspace_id', :value, true)"),
            {"value": str(workspace_id)},
        )
    if invite_token_hash is not None:
        await session.execute(
            text("SELECT set_config('app.invite_token_hash', :value, true)"),
            {"value": invite_token_hash},
        )
