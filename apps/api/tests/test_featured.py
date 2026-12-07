"""Sample questions are answered from the saved run: instant, no AI call."""

import json

import pytest
from sqlalchemy import text

from app.db.session import platform_session, workspace_session
from app.gateway.providers import FakeProvider
from tests.test_api import _login, client  # noqa: F401  (fixture)

pytestmark = pytest.mark.db

QUESTION = "Which test agreements mention featured answers?"


def _cites(doc_id) -> list[dict]:
    return [{"n": 1, "document_id": str(doc_id), "document_title": "Test", "page": 1, "quote": "q",
             "char_start": 0, "char_end": 1}]


async def test_featured_answer_is_served_without_ai(client):  # noqa: F811
    await _login(client)
    async with platform_session() as s:
        ws_id = (await s.execute(text("SELECT id FROM workspaces WHERE slug = 'contracts'"))).scalar_one()
    async with workspace_session(ws_id) as s:
        doc = (await s.execute(text("SELECT id FROM documents WHERE visibility IS NULL LIMIT 1"))).scalar_one()
        cites = _cites(doc)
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


async def test_saved_answers_follow_document_visibility(client):  # noqa: F811
    """A saved answer citing a Legal-only contract is never shown to Sales; each group gets its own."""
    await _login(client)
    question = "Which test agreements are restricted?"
    async with platform_session() as s:
        ws_id = (await s.execute(text("SELECT id FROM workspaces WHERE slug = 'contracts'"))).scalar_one()

    async def add(where: str, answer: str) -> None:
        async with workspace_session(ws_id) as s:
            doc = (await s.execute(text(f"SELECT id FROM documents WHERE {where} LIMIT 1"))).scalar_one()
            await s.execute(text(
                "INSERT INTO answers (workspace_id, question, answer_text, status, citations, is_featured) "
                "VALUES (:w, :q, :a, 'answered', CAST(:c AS jsonb), true)"),
                {"w": ws_id, "q": question, "a": answer, "c": json.dumps(_cites(doc))})

    async def ask_as(persona: str) -> str:
        await client.post("/api/v1/persona", json={"persona": persona})
        async with client.stream("POST", "/api/v1/w/contracts/ask", json={"question": question}) as r:
            return "".join([chunk async for chunk in r.aiter_text()])

    try:
        await add("'legal' = ANY(visibility)", "LEGAL-ONLY TEXT [S1].")
        body = await ask_as("sales")
        assert "LEGAL-ONLY TEXT" not in body and '"saved": true' not in body
        assert "LEGAL-ONLY TEXT" not in (await client.get("/api/v1/w/contracts/answers/featured")).text
        assert "LEGAL-ONLY TEXT" in await ask_as("legal")
        # a newer saved answer for everyone: Sales gets it, Legal keeps the one using its own documents
        await add("visibility IS NULL", "PUBLIC TEXT [S1].")
        assert "PUBLIC TEXT" in await ask_as("sales")
        assert "LEGAL-ONLY TEXT" in await ask_as("legal")
    finally:
        async with workspace_session(ws_id) as s:
            await s.execute(text("DELETE FROM answers WHERE question = :q"), {"q": question})
