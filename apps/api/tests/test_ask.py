"""Ask pipeline with the fake provider: citations are validated, NOT_FOUND becomes a refusal."""

import pytest
from sqlalchemy import text

from app.ask.service import NOT_FOUND_MESSAGE, answer_once
from app.db.session import dispose_engine, platform_session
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
    FakeProvider.responder = lambda req: "It is governed by New York law [S1]. Also see [S9]."
    done = await answer_once(contracts_ws, "Which agreements are governed by New York law?",
                             provider="fake", save=False)
    assert done["status"] == "answered"
    assert [c["n"] for c in done["citations"]] == [1]
    assert "[S9]" not in done["answer"]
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
