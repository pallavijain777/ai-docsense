"""Ask pipeline with the fake provider: citations are validated, NOT_FOUND becomes a refusal."""

import pytest
from sqlalchemy import text

from app.ask.service import NOT_FOUND_MESSAGE, answer_once
from app.db.session import dispose_engine, platform_session, workspace_session
from app.gateway.providers import FakeProvider
from tests.test_api import _login, client  # noqa: F401  (shared fixture)

pytestmark = pytest.mark.db

ORDER = ("Tax Invoice/Bill of Supply/Cash Memo\nOrder Number: 406-1111111-2222222\nSold By :\nETRADE MARKETING\n"
         "PAN No: AAAAA0000A\nGST Registration No: 00AAAAA0000A1Z5\nPlace of supply: MAHARASHTRA\n"
         "Please note that this invoice is not a demand for payment\nDescription\nAnti-skid mat\nTOTAL:\n348.00\n")


@pytest.fixture
async def contracts_ws():
    async with platform_session() as s:
        ws = (await s.execute(text("SELECT id FROM workspaces WHERE slug = 'contracts'"))).scalar_one()
    yield ws
    FakeProvider.responder = None
    await dispose_engine()


async def test_answer_keeps_only_real_citations(contracts_ws):
    FakeProvider.responder = lambda req: "It is governed by New York law [S1]. Also see [S99]."
    done = await answer_once(contracts_ws, "Which agreements are governed by New York law?",
                             provider="fake", save=False)
    assert done["status"] == "answered"
    assert [c["n"] for c in done["citations"]] == [1]
    assert "[S99]" not in done["answer"]
    assert done["citations"][0]["page"] >= 1 and done["citations"][0]["quote"]


async def test_model_not_found_becomes_refusal(contracts_ws):
    FakeProvider.responder = lambda req: "NOT_FOUND"
    done = await answer_once(contracts_ws, "What is the governing law?", provider="fake", save=False)
    assert done["status"] == "not_found" and done["answer"] == NOT_FOUND_MESSAGE


async def test_unrelated_question_refused_without_ai_call(contracts_ws):
    FakeProvider.responder = lambda req: pytest.fail("the model should not be called")  # type: ignore[return-value]
    done = await answer_once(contracts_ws, "What is the best recipe for chocolate chip cookies?",
                             provider="fake", save=False)
    assert done["status"] == "not_found"
    assert done["cost_usd"] == 0


async def test_list_answer_always_says_it_may_be_incomplete(contracts_ws):
    FakeProvider.responder = lambda req: "Closest matches found:\n- The Deltathree Service Agreement [S1]."
    done = await answer_once(contracts_ws, "Which agreements are governed by New York law?",
                             provider="fake", scope="admin", save=False)
    assert done["answer"].endswith("Other documents may match too.")
    assert done["citations"][0]["places"]


async def _slug(ws) -> str:  # noqa: ANN001
    async with platform_session() as s:
        return (await s.execute(text("SELECT slug FROM workspaces WHERE id = :w"), {"w": ws})).scalar_one()


async def _own_workspace(client, text_: str):  # noqa: ANN001
    await _login(client)
    slug = (await client.post("/api/v1/sandbox", json={"template": "invoices", "with_samples": False})).json()["slug"]
    r = await client.post(f"/api/v1/w/{slug}/documents", files={"file": ("order.txt", text_.encode())})
    assert r.status_code == 200, r.text
    async with platform_session() as s:
        return (await s.execute(text("SELECT id FROM workspaces WHERE slug = :s"), {"s": slug})).scalar_one()


async def test_small_workspace_is_read_in_full(client):  # noqa: F811
    """A vague question that search scores as irrelevant still reaches the model, with every document."""
    ws = await _own_workspace(client, ORDER)
    seen = []
    FakeProvider.responder = lambda req: seen.append(req.user) or "The seller is Etrade Marketing [S1]. Zebra [S1]."
    done = await answer_once(ws, "who is thr supplier", provider="fake", save=False)
    assert done["status"] == "answered" and "ETRADE MARKETING" in seen[0]
    assert "include every document" in seen[0]
    places = done["citations"][0]["places"]
    assert "ETRADE MARKETING" in places[0]["quote"]
    assert places[1]["quote"].startswith("Tax Invoice")  # nothing fits that sentence: the start of the section


async def test_own_documents_skip_the_relevance_check(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.search.retrieve.READ_ALL_CHARS", 10)  # too big to read in full, so it is searched
    ws = await _own_workspace(client, ORDER)
    FakeProvider.responder = lambda req: "The seller is Etrade Marketing [S1]."
    done = await answer_once(ws, "what did I buy", provider="fake", save=False)
    assert done["top_score"] < -1 and done["status"] == "answered"


async def test_list_questions_see_every_documents_fields(client, monkeypatch):  # noqa: F811
    """Fields extracted from every document are sources too; citing one opens the passage its value came from."""
    import json

    monkeypatch.setattr("app.search.retrieve.READ_ALL_CHARS", 10)  # searched, not read in full
    ws = await _own_workspace(client, ORDER)
    slug = await _slug(ws)
    doc = (await client.get(f"/api/v1/w/{slug}/documents")).json()["documents"][0]["id"]
    FakeProvider.responder = lambda req: json.dumps({"fields": [
        {"key": "supplier_name", "found": True, "value": "ETRADE MARKETING", "quote": "ETRADE MARKETING", "page": 1,
         "certainty": "high"},
        {"key": "total_amount", "found": True, "value": "348.00", "quote": "348.00", "page": 1, "certainty": "high"}]})
    assert (await client.post(f"/api/v1/w/{slug}/documents/{doc}/extract")).status_code == 200

    seen = []
    FakeProvider.responder = lambda req: seen.append(req.user) or "The order from ETRADE MARKETING came to ₹348.00 in total [S2]."
    done = await answer_once(ws, "Which suppliers charged more than 300?", provider="fake", save=False)
    prompt = seen[-1]  # the answer call (a planner call may come first)
    assert 'kind="extracted fields"' in prompt and "Supplier: ETRADE MARKETING" in prompt
    assert "Due date: not stated" in prompt
    place = done["citations"][0]["places"][0]
    assert place["quote"] == "348.00" and ORDER[place["char_start"]:place["char_end"]] == "348.00"


async def test_feedback_one_rating_per_person(client):  # noqa: F811
    ws = await _own_workspace(client, ORDER)
    slug = await _slug(ws)
    FakeProvider.responder = lambda req: "The seller is Etrade Marketing [S1]."
    done = await answer_once(ws, "who is the seller", provider="fake", user_id=client.created_users[-1])
    url = f"/api/v1/w/{slug}/answers/{done['answer_id']}/feedback"
    assert (await client.post(url, json={"rating": "up"})).status_code == 200
    r = await client.post(url, json={"rating": "down", "comment": "  Missed the fee invoice  "})
    assert r.status_code == 200 and r.json()["rating"] == "down"
    async with workspace_session(ws) as s:
        rows = (await s.execute(text("SELECT rating, comment FROM answer_feedback"))).all()
    assert [tuple(r) for r in rows] == [("down", "Missed the fee invoice")]
    assert (await client.post(url, json={"rating": "meh"})).status_code == 422

    client.cookies.clear()
    await _login(client)  # someone else can't rate another person's private answer
    assert (await client.post(url, json={"rating": "up"})).status_code in (403, 404)
