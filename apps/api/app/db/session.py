"""Database sessions.

The API connects as the non-owner app role, so Postgres row-level security applies to every query.
`workspace_session()` opens a transaction and sets `app.workspace_id` for that transaction only;
workspace tables then return (and accept) rows for that workspace and nothing else.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from uuid import UUID

from pgvector.asyncpg import register_vector
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine, _sessionmaker
    if _engine is None:
        _engine = create_async_engine(get_settings().database_url, pool_size=5, max_overflow=5, pool_pre_ping=True)

        @event.listens_for(_engine.sync_engine, "connect")
        def _on_connect(dbapi_connection, _record):  # noqa: ANN001
            dbapi_connection.run_async(register_vector)

        _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def _maker() -> async_sessionmaker[AsyncSession]:
    get_engine()
    assert _sessionmaker is not None
    return _sessionmaker


@asynccontextmanager
async def platform_session() -> AsyncIterator[AsyncSession]:
    """Session for platform tables (workspaces, users, ledger, audit). Workspace tables return no rows."""
    async with _maker()() as session, session.begin():
        yield session


# Groups the current caller may see within a workspace (documents with a visibility list).
# "*" = all groups: the default for internal jobs (ingestion, evals, CLI). Every HTTP request that touches a
# workspace goes through auth.workspace_access, which narrows this to the visitor's groups ("" = none).
current_groups: ContextVar[str] = ContextVar("current_groups", default="*")


@asynccontextmanager
async def workspace_session(workspace_id: UUID) -> AsyncIterator[AsyncSession]:
    """Session scoped to one workspace (and to the caller's groups) by row-level security."""
    async with _maker()() as session, session.begin():
        await session.execute(
            text("SELECT set_config('app.workspace_id', :ws, true), set_config('app.user_groups', :g, true)"),
            {"ws": str(workspace_id), "g": current_groups.get()},
        )
        yield session


async def dispose_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _sessionmaker = None
