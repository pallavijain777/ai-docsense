"""Sample questions are answered from the saved run: instant, no AI call."""

import json

import pytest
from sqlalchemy import text

from app.db.session import platform_session, workspace_session
from app.gateway.providers import FakeProvider
from tests.test_api import _login, client  # noqa: F401  (fixture)

pytestmark = pytest.mark.db

QUESTION = "Which test agreements mention featured answers?"


async def test_featured_answer_is_served_without_ai(client):  # noqa: F811
    await _login(client)
    async with platform_session() as s:
        ws_id = (await s.execute(text("SELECT id FROM workspaces WHERE slug = 'contracts'"))).scalar_one()
    cites = [{"n": 1, "document_id": "00000000-0000-0000-0000-000000000000", "document_title": "Test",
              "page": 1, "quote": "q", "char_start": 0, "char_end": 1}]
    async with workspace_session(ws_id) as s:
        aid = (await s.execute(text(
            "INSERT INTO answers (workspace_id, question, answer_text, status, citations, timings, model, cost_usd, "
            "is_featured) VALUES (:w, :q, 'Saved answer [S1].', 'answered', CAST(:c AS jsonb), '{\"total\": 1500}', "
            "'claude-haiku-5-5', 0.0012, true) RETURNING id"), {"w": ws_id, "q": QUESTION, "c": json.dumps(cites)})).scalar_one()

    def boom(req):
        raise AssertionError("the AI must not be called for a saved sample answer")

    FakeProvider.responder = boom
    try:
        # different case and spacing still matches
        async with client.stream("POST", "/api/v1/w/contracts/ask",
                                 json={"question": "  which test agreements   mention FEATURED answers? "}) as r:
            body = "".join([chunk async for chunk in r.aiter_text()])
        assert '"saved": true' in body and '"cost_usd": 0.0' in body and "Saved answer [S1]." in body
        assert '"original_cost_usd": 0.0012' in body
        # nothing new was stored for the visitor
        async with workspace_session(ws_id) as s:
            n = (await s.execute(text("SELECT count(*) FROM answers WHERE question ILIKE :q"),
                                 {"q": "%featured answers%"})).scalar()
        assert n == 1
    finally:
        async with workspace_session(ws_id) as s:
            await s.execute(text("DELETE FROM answers WHERE id = :i"), {"i": aid})
