"""Ask pipeline with the fake provider: citations are validated, NOT_FOUND becomes a refusal."""

import pytest
from sqlalchemy import text

from app.ask.service import NOT_FOUND_MESSAGE, answer_once
from app.db.session import dispose_engine, platform_session
from app.gateway.providers import FakeProvider

pytestmark = pytest.mark.db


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
