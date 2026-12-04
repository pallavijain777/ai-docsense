"""Proves workspace data separation is enforced by Postgres itself, not by API filters.

Two throwaway workspaces are created as the owner. The app role then:
- sees only its own workspace's documents,
- sees nothing when no workspace is set,
- cannot insert a row into another workspace,
- cannot read the other workspace even with an explicit WHERE on its id.
"""

import uuid

import pytest
from sqlalchemy import create_engine, text

from app.config import get_settings

pytestmark = pytest.mark.db


def _sync_app_url() -> str:
    return get_settings().database_url.replace("+asyncpg", "+psycopg")


@pytest.fixture(scope="module")
def two_workspaces():
    owner = create_engine(get_settings().database_owner_url)
    ids = {}
    with owner.begin() as conn:
        for name in ("a", "b"):
            ws = conn.execute(
                text("INSERT INTO workspaces (slug, name, doc_type) VALUES (:s, :n, 'test') RETURNING id"),
                {"s": f"test-{name}-{uuid.uuid4().hex[:8]}", "n": f"Test {name}"},
            ).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO documents (workspace_id, title, filename, mime, sha256) "
                    "VALUES (:ws, :t, 'x.pdf', 'application/pdf', :h)"
                ),
                {"ws": ws, "t": f"secret doc {name}", "h": uuid.uuid4().hex},
            )
            ids[name] = ws
    yield ids
    with owner.begin() as conn:
        conn.execute(text("DELETE FROM workspaces WHERE id IN (:a, :b)"), ids)
    owner.dispose()


def _titles(conn, where: str = "", params: dict | None = None) -> list[str]:
    return [r[0] for r in conn.execute(text(f"SELECT title FROM documents {where}"), params or {})]


def test_sees_only_own_workspace(two_workspaces):
    app = create_engine(_sync_app_url())
    with app.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(two_workspaces["a"])})
        assert _titles(conn) == ["secret doc a"]
    app.dispose()


def test_sees_nothing_without_workspace(two_workspaces):
    app = create_engine(_sync_app_url())
    with app.begin() as conn:
        assert _titles(conn) == []
    app.dispose()


def test_explicit_filter_on_other_workspace_returns_nothing(two_workspaces):
    app = create_engine(_sync_app_url())
    with app.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(two_workspaces["a"])})
        assert _titles(conn, "WHERE workspace_id = :b", {"b": two_workspaces["b"]}) == []
    app.dispose()


def test_cannot_insert_into_other_workspace(two_workspaces):
    app = create_engine(_sync_app_url())
    with pytest.raises(Exception, match="row-level security"):
        with app.begin() as conn:
            conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(two_workspaces["a"])})
            conn.execute(
                text(
                    "INSERT INTO documents (workspace_id, title, filename, mime, sha256) "
                    "VALUES (:ws, 'planted', 'x.pdf', 'application/pdf', 'zzz')"
                ),
                {"ws": two_workspaces["b"]},
            )
    app.dispose()
