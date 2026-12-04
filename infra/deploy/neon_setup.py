"""Set up the hosted Neon database from the local one. Safe to re-run only on an EMPTY Neon database.

Reads NEON_OWNER_URL from .env.deploy (repo root, git-ignored). Never prints secrets.
1. Creates the pgvector extension and the non-owner app role `docsense_app` (NOBYPASSRLS), saving its
   generated password to .env.deploy as NEON_APP_PASSWORD.
2. Runs the Alembic migrations as the owner (schema, row-level security policies, grants).
3. Copies the data from the local Docker database (pg_dump --data-only), keeping only the three public
   sample workspaces: test workspaces, users, fake answers, audit log and cost ledger are removed.

Run with the API's virtualenv:  apps/api/.venv/Scripts/python.exe infra/deploy/neon_setup.py
"""

import os
import secrets
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env.deploy"
LOCAL_CONTAINER = "docsense-db-1"
APP_ROLE = "docsense_app"


def read_env() -> dict[str, str]:
    if not ENV_FILE.exists():
        sys.exit(f"Missing {ENV_FILE}. Add a line NEON_OWNER_URL=postgresql://... first.")
    env = {}
    for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    if not env.get("NEON_OWNER_URL", "").startswith("postgres"):
        sys.exit("NEON_OWNER_URL in .env.deploy must be a postgresql://... connection string.")
    return env


def save_env(key: str, value: str) -> None:
    text = ENV_FILE.read_text(encoding="utf-8-sig")
    if not text.endswith("\n"):
        text += "\n"
    ENV_FILE.write_text(text + f"{key}={value}\n", encoding="utf-8")


def libpq_url(url: str) -> str:
    """postgresql+psycopg://... or postgres://... -> postgresql://... (for psycopg/psql)."""
    parts = urlsplit(url)
    return urlunsplit(("postgresql",) + tuple(parts)[1:])


def main() -> None:
    env = read_env()
    owner = libpq_url(env["NEON_OWNER_URL"])
    host = urlsplit(owner).hostname
    print(f"Neon host: {host}")

    app_pw = env.get("NEON_APP_PASSWORD")
    if not app_pw:
        app_pw = secrets.token_urlsafe(32)
        save_env("NEON_APP_PASSWORD", app_pw)
        print("Generated the app role password and saved it to .env.deploy")

    with psycopg.connect(owner, autocommit=True) as conn:
        cur = conn.cursor()
        tables = cur.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tablename = 'workspaces'").fetchone()[0]
        if tables:
            sys.exit("Neon already has the DocSense tables; refusing to overwrite. (Re-run only on an empty database.)")
        db = cur.execute("SELECT current_database()").fetchone()[0]
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
        exists = cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (APP_ROLE,)).fetchone()
        verb = "ALTER" if exists else "CREATE"
        cur.execute(sql.SQL(
            "{} ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE").format(
            sql.SQL(verb), sql.Identifier(APP_ROLE), sql.Literal(app_pw)))
        cur.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(db), sql.Identifier(APP_ROLE)))
        cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(APP_ROLE)))
        print(f"Extension vector ready; role {APP_ROLE} {verb.lower()}d (no RLS bypass)")

    # 2. migrations, as the owner
    api = ROOT / "apps" / "api"
    menv = dict(os.environ, DATABASE_OWNER_URL=owner.replace("postgresql://", "postgresql+psycopg://", 1))
    subprocess.run([str(api / ".venv" / "Scripts" / "alembic.exe"), "upgrade", "head"], cwd=api, env=menv, check=True)
    print("Migrations applied")

    # 3. data copy
    dump = subprocess.run(
        ["docker", "exec", LOCAL_CONTAINER, "pg_dump", "-U", "docsense_owner", "-d", "docsense", "--data-only",
         "--no-owner", "--no-privileges", "--exclude-table=alembic_version"],
        check=True, capture_output=True).stdout
    print(f"Local data dump: {len(dump) / 1e6:.1f} MB")

    with psycopg.connect(owner) as conn:
        rls = [r[0] for r in conn.execute(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relforcerowsecurity").fetchall()]

    def alter(force: bool) -> bytes:
        kw = "FORCE" if force else "NO FORCE"
        return "".join(f'ALTER TABLE public."{t}" {kw} ROW LEVEL SECURITY;\n' for t in rls).encode()

    cleanup = b"""
DELETE FROM public.workspaces WHERE NOT is_public_demo;
DELETE FROM public.answers;
DELETE FROM public.reviews;
DELETE FROM public.memberships;
DELETE FROM public.audit_log;
DELETE FROM public.ai_calls;
DELETE FROM public.users;
"""
    # One transaction: lift FORCE (owner then bypasses RLS), load, clean, restore FORCE. All or nothing.
    script = b"\\set ON_ERROR_STOP on\nBEGIN;\n" + alter(False) + dump + cleanup + alter(True) + b"COMMIT;\n"
    subprocess.run(
        ["docker", "exec", "-i", "-e", "NEON_URL", LOCAL_CONTAINER, "sh", "-c", 'psql "$NEON_URL" -q -X -f -'],
        input=script, env=dict(os.environ, NEON_URL=owner), check=True, stdout=subprocess.DEVNULL)
    print(f"Data copied; row-level security re-forced on {len(rls)} tables")

    with psycopg.connect(owner) as conn:
        rows = conn.execute(
            "SELECT (SELECT count(*) FROM workspaces), (SELECT count(*) FROM users), "
            "(SELECT count(*) FROM eval_runs), (SELECT pg_size_pretty(pg_database_size(current_database())))"
        ).fetchone()
        docs = conn.execute("SELECT count(*) FROM documents").fetchone()[0]
    print(f"Neon now has: {rows[0]} workspaces, {docs} documents, {rows[1]} users, {rows[2]} eval runs, size {rows[3]}")

    # 4. prove the app role is subject to RLS (sees no workspace rows without app.workspace_id)
    app_url = urlunsplit(urlsplit(owner)._replace(
        netloc=f"{APP_ROLE}:{app_pw}@{urlsplit(owner).hostname}" + (f":{urlsplit(owner).port}" if urlsplit(owner).port else "")))
    with psycopg.connect(app_url) as conn:
        visible = conn.execute("SELECT count(*) FROM documents").fetchone()[0]
        bypass = conn.execute("SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user").fetchone()[0]
    print(f"App role check: bypass RLS = {bypass}; documents visible without a workspace = {visible} (expect 0)")


if __name__ == "__main__":
    main()
