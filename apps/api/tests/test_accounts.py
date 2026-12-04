"""Free accounts: register, sign in, guest upgrade keeps workspaces, safe errors, rate limits."""

import uuid

import httpx
import pytest
from sqlalchemy import text

from app.db.session import dispose_engine, platform_session
from app.main import app

pytestmark = pytest.mark.db
PASSWORD = "correct horse battery 42"


@pytest.fixture
async def emails():
    made: list[str] = []
    yield made
    async with platform_session() as db:
        for e in made:
            await db.execute(text("DELETE FROM workspaces WHERE id IN (SELECT m.workspace_id FROM memberships m "
                                  "JOIN users u ON u.id = m.user_id WHERE lower(u.email) = :e AND m.role = 'owner')"),
                             {"e": e})
            await db.execute(text("DELETE FROM audit_log WHERE details->>'email' = :e OR actor_id IN "
                                  "(SELECT id FROM users WHERE lower(email) = :e)"), {"e": e})
            await db.execute(text("DELETE FROM users WHERE lower(email) = :e"), {"e": e})
    await dispose_engine()


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def new_email(emails: list[str]) -> str:
    e = f"test-{uuid.uuid4().hex[:10]}@example.com"
    emails.append(e)
    return e


async def test_register_sign_in_and_out(emails):
    email = new_email(emails)
    async with client() as c:
        r = await c.post("/api/v1/auth/register", json={"email": email.upper(), "password": PASSWORD,
                                                       "display_name": "Test User"})
        assert r.status_code == 200, r.text
        assert r.json()["user"]["email"] == email and r.json()["user"]["is_demo"] is False
        me = (await c.get("/api/v1/me")).json()["user"]
        assert me["email"] == email and me["display_name"] == "Test User"
        await c.post("/api/v1/auth/logout")
        assert (await c.get("/api/v1/me")).json()["user"] is None
        r = await c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
        assert r.status_code == 200 and r.json()["user"]["email"] == email
    async with platform_session() as db:
        stored = (await db.execute(text("SELECT password_hash FROM users WHERE email = :e"), {"e": email})).scalar_one()
    assert stored.startswith("$argon2id$") and PASSWORD not in stored


async def test_guest_upgrade_keeps_private_workspace(emails):
    async with client() as c:
        await c.post("/api/v1/auth/demo-login")
        slug = (await c.post("/api/v1/sandbox", json={"template": "contracts"})).json()["slug"]
        r = await c.post("/api/v1/auth/register", json={"email": new_email(emails), "password": PASSWORD})
        assert r.json()["user"]["upgraded_guest"] is True
        mine = [w["slug"] for w in (await c.get("/api/v1/workspaces")).json()["workspaces"] if w["role"] == "owner"]
        assert slug in mine
        named = await c.post("/api/v1/sandbox", json={"template": "invoices", "name": "Q4 supplier invoices"})
        assert named.status_code == 200
        ws = {w["slug"]: w for w in (await c.get("/api/v1/workspaces")).json()["workspaces"]}
        assert ws[named.json()["slug"]]["name"] == "Q4 supplier invoices"
        assert (await c.delete(f"/api/v1/workspaces/{named.json()['slug']}")).status_code == 200
        assert (await c.delete("/api/v1/workspaces/contracts")).status_code == 404  # samples can't be deleted


async def test_validation_and_safe_errors(emails):
    email = new_email(emails)
    async with client() as c:
        assert (await c.post("/api/v1/auth/register", json={"email": "not-an-email", "password": PASSWORD})).status_code == 422
        r = await c.post("/api/v1/auth/register", json={"email": email, "password": "short"})
        assert r.status_code == 422 and "10 characters" in r.json()["detail"]
        assert (await c.post("/api/v1/auth/register", json={"email": email, "password": "password123"})).status_code == 422
        assert (await c.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})).status_code == 200
    async with client() as c:
        dup = await c.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})
        assert dup.status_code == 422 and "already exists" in dup.json()["detail"]
        wrong = await c.post("/api/v1/auth/login", json={"email": email, "password": "wrong password!!"})
        unknown = await c.post("/api/v1/auth/login", json={"email": "nobody-" + email, "password": PASSWORD})
        assert wrong.status_code == unknown.status_code == 401
        assert wrong.json()["detail"] == unknown.json()["detail"]  # doesn't reveal which emails exist


async def test_failed_logins_are_rate_limited(emails):
    email = new_email(emails)
    async with client() as c:
        await c.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})
    async with client() as c:
        codes = [(await c.post("/api/v1/auth/login", json={"email": email, "password": f"wrong-{i}-xxxxx"})).status_code
                 for i in range(6)]
        assert codes[:5] == [401] * 5 and codes[5] == 429
        locked = await c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
        assert locked.status_code == 429  # even the right password waits out the lockout
