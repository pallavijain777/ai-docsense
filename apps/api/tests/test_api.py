"""End-to-end API flow with the fake provider."""

import httpx
import pytest
from sqlalchemy import text

from app.config import get_settings
from app.db.session import dispose_engine, platform_session
from app.gateway.providers import FakeProvider
from app.main import app

pytestmark = pytest.mark.db

CONTRACT_TEXT = (
    "MASTER SERVICES AGREEMENT\n\nThis Master Services Agreement is entered into by Northwind Traders Ltd and "
    "Contoso Analytics Inc. 1. Term. The initial term is two years and renews automatically for one year "
    "unless either party gives sixty days notice. 2. Governing Law. This Agreement is governed by the laws of "
    "the State of Delaware. 3. Liability. Each party's total liability is capped at the fees paid in the "
    "previous twelve months.\n"
)


@pytest.fixture
async def client():
    settings = get_settings()
    old = settings.default_provider
    settings.default_provider = "fake"
    transport = httpx.ASGITransport(app=app)
    created_users: list = []
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        c.created_users = created_users  # type: ignore[attr-defined]
        yield c
    settings.default_provider = old
    FakeProvider.responder = None
    async with platform_session() as s:  # remove sandboxes and users made by the test
        for uid in created_users:
            await s.execute(text("DELETE FROM workspaces WHERE id IN (SELECT workspace_id FROM memberships "
                                 "WHERE user_id = :u AND role = 'owner')"), {"u": uid})
            await s.execute(text("DELETE FROM ai_calls WHERE user_id = :u"), {"u": uid})
            await s.execute(text("DELETE FROM audit_log WHERE actor_id = :u"), {"u": uid})
            await s.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})
    await dispose_engine()


async def _login(c: httpx.AsyncClient) -> str:
    r = await c.post("/api/v1/auth/demo-login")
    assert r.status_code == 200
    uid = r.json()["user"]["id"]
    c.created_users.append(uid)  # type: ignore[attr-defined]
    return uid


async def test_requires_session(client):
    assert (await client.get("/api/v1/w/contracts")).status_code == 401


async def test_demo_flow(client):
    await _login(client)
    ws = (await client.get("/api/v1/w/contracts")).json()["workspace"]
    assert ws["role"] == "viewer" and ws["documents"] >= 30 and not ws["can_edit"]

    FakeProvider.responder = lambda req: "The agreement is governed by New York law [S1]."
    async with client.stream("POST", "/api/v1/w/contracts/ask",
                             json={"question": "Which agreements are governed by New York law?"}) as r:
        body = "".join([chunk async for chunk in r.aiter_text()])
    assert "event: done" in body and '"status": "answered"' in body

    # sample workspace is read-only
    r = await client.post("/api/v1/w/contracts/documents", files={"file": ("x.txt", CONTRACT_TEXT.encode())})
    assert r.status_code == 403


async def test_sandbox_is_private(client):
    await _login(client)
    slug = (await client.post("/api/v1/sandbox", json={"template": "contracts"})).json()["slug"]
    r = await client.post(f"/api/v1/w/{slug}/documents", files={"file": ("msa.txt", CONTRACT_TEXT.encode())})
    assert r.status_code == 200, r.text
    detail = (await client.get(f"/api/v1/w/{slug}")).json()
    assert detail["workspace"]["documents"] == 1 and len(detail["fields"]) == 10

    # a different visitor cannot see it
    other = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    async with other:
        other.created_users = client.created_users  # type: ignore[attr-defined]
        await _login(other)
        assert (await other.get(f"/api/v1/w/{slug}")).status_code == 404
        assert (await other.get(f"/api/v1/w/{slug}/documents")).status_code == 404
