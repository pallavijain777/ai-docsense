"""The invoice extraction scorer gives 100% when the model returns the ground truth (fake provider)."""

import pytest
from sqlalchemy import text

from app.db.session import dispose_engine, platform_session
from app.evals.run import run_invoice_extraction
from app.gateway.providers import FakeProvider
from tests.test_phase2 import truth_responder

pytestmark = pytest.mark.db


async def test_scorer_perfect_on_ground_truth():
    FakeProvider.responder = truth_responder
    async with platform_session() as s:
        ws = (await s.execute(text("SELECT id FROM workspaces WHERE slug = 'invoices'"))).scalar_one()
    from app.config import get_settings

    old = get_settings().default_provider
    get_settings().default_provider = "fake"
    try:
        m = await run_invoice_extraction(ws, "test scorer", docs=6)
        assert m["field_accuracy"] == 1.0 and m["fields_scored"] == 60
    finally:
        get_settings().default_provider = old
        FakeProvider.responder = None
        async with platform_session() as s:  # leave the shared sample workspace exactly as it was
            await s.execute(text("SELECT set_config('app.workspace_id', :w, true)"), {"w": str(ws)})
            await s.execute(text("DELETE FROM eval_runs WHERE label = 'test scorer'"))
            await s.execute(text("DELETE FROM eval_sets WHERE name = 'invoices-synthetic' AND NOT EXISTS "
                                 "(SELECT 1 FROM eval_runs r WHERE r.set_id = eval_sets.id)"))
            await s.execute(text("DELETE FROM extraction_runs"))
            await s.execute(text("DELETE FROM document_checks"))
            await s.execute(text("DELETE FROM ai_calls WHERE provider = 'fake'"))
        await dispose_engine()
