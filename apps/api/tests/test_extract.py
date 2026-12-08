"""Extraction with the fake provider: real quotes are located; invented quotes go to review."""

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.db.session import dispose_engine, platform_session, workspace_session
from app.extract.service import extract_document, find_on_page, find_quote
from app.gateway.providers import FakeProvider

pytestmark = pytest.mark.db


def test_find_quote_tolerates_whitespace_and_case():
    doc = "This Agreement shall be governed by\nthe laws of the State of  New York."
    assert find_quote(doc, "governed by the laws of the state of New York") is not None
    assert find_quote(doc, "governed by the laws of California") is None


def test_quote_is_found_on_the_page_the_model_named():
    fee, goods = "Invoice Date : 25.11.2026\nFee 5.00", "Invoice Date : 25.11.2026\nPouch 130.00"
    pages = [SimpleNamespace(page_no=1, char_offset=0, text=fee),
             SimpleNamespace(page_no=2, char_offset=len(fee) + 2, text=goods)]
    full = f"{fee}\n\n{goods}"
    assert find_on_page(full, pages, "Invoice Date : 25.11.2026", 2)[0] == len(fee) + 2
    assert find_on_page(full, pages, "Fee 5.00", 2) == find_quote(full, "Fee 5.00")  # wrong page: look everywhere


@pytest.fixture
async def doc():
    async with platform_session() as s:
        ws = (await s.execute(text("SELECT id FROM workspaces WHERE slug = 'contracts'"))).scalar_one()
    async with workspace_session(ws) as s:
        d = (await s.execute(text(
            "SELECT d.id, p.text FROM documents d JOIN document_pages p ON p.document_id = d.id AND p.page_no = 1 "
            "ORDER BY d.created_at LIMIT 1"))).one()
    yield ws, d.id, d.text
    FakeProvider.responder = None
    async with workspace_session(ws) as s:
        await s.execute(text("DELETE FROM extraction_runs WHERE document_id = :d"), {"d": d.id})
    await dispose_engine()


async def test_extraction_scores_and_routes_values(doc):
    ws, doc_id, page1 = doc
    real_quote = " ".join(page1.split()[5:25])

    def responder(req):
        return json.dumps({"fields": [
            {"key": "parties", "found": True, "value": "Acme; Beta", "quote": real_quote, "page": 1,
             "certainty": "high"},
            {"key": "governing_law", "found": True, "value": "Mars", "quote": "governed by the laws of Mars",
             "page": 1, "certainty": "high"},
            {"key": "exclusivity", "found": False, "value": "", "quote": "", "page": 0, "certainty": "low"},
        ]})

    FakeProvider.responder = responder
    summary = await extract_document(ws, doc_id, provider="fake")
    async with workspace_session(ws) as s:
        rows = {r.key: r for r in await s.execute(text(
            "SELECT f.key, v.status, v.confidence, v.page, v.char_start FROM extracted_values v "
            "JOIN field_definitions f ON f.id = v.field_id WHERE v.document_id = :d"), {"d": doc_id})}
    assert rows["parties"].status == "auto_accepted" and rows["parties"].char_start is not None
    assert rows["parties"].page == 1
    assert rows["governing_law"].status == "needs_review"  # quote not in the document
    assert rows["exclusivity"].status == "not_found"
    assert summary["auto_accepted"] == 1 and summary["needs_review"] == 1
