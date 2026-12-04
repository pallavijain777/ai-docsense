"""Phase 2 end to end with the fake provider: sample copy → extraction → checks → review → compare → export.

The fake model answers with each synthetic invoice's ground truth, so the business-rule checks must flag
exactly the problems planted by data/scripts/make_invoices.py.
"""

import json

import httpx
import pytest
from sqlalchemy import text

from app.config import get_settings
from app.db.session import dispose_engine, platform_session
from app.gateway.providers import FakeProvider
from app.main import app

pytestmark = pytest.mark.db

TRUTH = json.loads((get_settings().data_dir / "samples" / "invoices" / "ground_truth.json").read_text("utf-8"))
FIELDS = ["supplier_name", "supplier_vat_id", "invoice_number", "invoice_date", "due_date", "currency", "po_number",
          "subtotal", "tax_amount", "total_amount"]


def truth_responder(req):
    doc = req.user.lower()
    entry = next(t for t in TRUTH if t["invoice_number"].lower() in doc and t["supplier_name"].lower() in doc)
    out = []
    for k in FIELDS:
        v = entry[k]
        out.append({"key": k, "found": v is not None, "value": "" if v is None else str(v),
                    "quote": entry["supplier_name"] if v is not None else "", "page": 1, "certainty": "high"})
    return json.dumps({"fields": out})


@pytest.fixture
async def client():
    s = get_settings()
    old = s.default_provider
    s.default_provider = "fake"
    FakeProvider.responder = truth_responder
    users: list = []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post("/api/v1/auth/demo-login")
        users.append(r.json()["user"]["id"])
        yield c
    s.default_provider = old
    FakeProvider.responder = None
    async with platform_session() as db:
        for uid in users:
            await db.execute(text("DELETE FROM workspaces WHERE id IN (SELECT workspace_id FROM memberships "
                                  "WHERE user_id = :u AND role = 'owner')"), {"u": uid})
            await db.execute(text("DELETE FROM ai_calls WHERE user_id = :u"), {"u": uid})
            await db.execute(text("DELETE FROM audit_log WHERE actor_id = :u"), {"u": uid})
            await db.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})
    await dispose_engine()


async def test_invoice_review_flow(client):
    r = await client.post("/api/v1/sandbox", json={"template": "invoices", "with_samples": True})
    assert r.status_code == 200, r.text
    slug = r.json()["slug"]
    assert r.json()["sample_documents"] == 24

    docs = (await client.get(f"/api/v1/w/{slug}/documents")).json()["documents"]
    by_file = {d["filename"]: d for d in docs}
    for d in docs:
        assert (await client.post(f"/api/v1/w/{slug}/documents/{d['id']}/extract")).status_code == 200

    table = (await client.get(f"/api/v1/w/{slug}/extractions/table")).json()
    failed = {row["document_id"]: set(row.get("failed_checks", [])) for row in table["rows"]}
    f = lambda name: failed.get(by_file[name]["id"], set())  # noqa: E731
    assert "Subtotal + tax = total" in f("invoice-05.pdf")
    assert "Not a duplicate" in f("invoice-11.pdf") and "Not a duplicate" not in f("invoice-03.pdf")
    assert "PO number present" in f("invoice-14.pdf")
    assert "Due date is after the invoice date" in f("invoice-17.pdf")
    assert "Amount in this supplier's usual range" in f("invoice-20.pdf")
    assert "Supplier tax ID present" in f("invoice-23.pdf")
    planted = {"invoice-05.pdf", "invoice-11.pdf", "invoice-14.pdf", "invoice-17.pdf", "invoice-20.pdf",
               "invoice-23.pdf"}
    false_alarms = [name for name in by_file if name not in planted and f(name)]
    assert false_alarms == [], f"checks flagged clean invoices: {false_alarms}"

    # a missing PO goes to the queue so a person confirms it (not silently 'resolved')
    queue = (await client.get(f"/api/v1/w/{slug}/review")).json()
    po_check = next(c for c in queue["checks"] if c["label"] == "PO number present")
    assert po_check["resolved"] is False

    # the failed total is in the review queue; correcting it clears the check
    queue = (await client.get(f"/api/v1/w/{slug}/review")).json()
    inv5 = by_file["invoice-05.pdf"]["id"]
    total = next(v for v in queue["values"] if v["document_id"] == inv5 and v["key"] == "total_amount")
    truth5 = next(t for t in TRUTH if t["file"] == "invoice-05.pdf")
    correct_total = round(truth5["subtotal"] + truth5["tax_amount"], 2)
    r = await client.post(f"/api/v1/w/{slug}/values/{total['id']}/review",
                          json={"action": "correct", "value": f"£{correct_total:,.2f}", "note": "Supplier typo"})
    assert r.status_code == 200 and r.json()["value"] == correct_total
    table = (await client.get(f"/api/v1/w/{slug}/extractions/table")).json()
    row5 = next(row for row in table["rows"] if row["document_id"] == inv5)
    assert "Subtotal + tax = total" not in row5.get("failed_checks", [])
    history = (await client.get(f"/api/v1/w/{slug}/review")).json()["history"]
    assert history[0]["action"] == "correct" and history[0]["note"] == "Supplier typo"

    # compare: the duplicate pair is identical; the large Kestrel invoice is an outlier among its peers
    ids = [by_file["invoice-03.pdf"]["id"], by_file["invoice-11.pdf"]["id"]]
    cmp = (await client.get(f"/api/v1/w/{slug}/compare", params={"ids": ",".join(ids)})).json()
    assert cmp["cells"]["total_amount"][ids[0]]["value"] == cmp["cells"]["total_amount"][ids[1]]["value"]
    kestrel = [by_file[f"invoice-{n:02d}.pdf"]["id"] for n in (2, 8, 20)]
    cmp = (await client.get(f"/api/v1/w/{slug}/compare", params={"ids": ",".join(kestrel)})).json()
    assert "outlier" in cmp["cells"]["total_amount"][kestrel[2]]["flags"]
    assert "outlier" not in cmp["cells"]["total_amount"][kestrel[0]]["flags"]  # the normal one isn't dragged in

    # export
    r = await client.get(f"/api/v1/w/{slug}/extractions/export.csv")
    assert r.status_code == 200 and r.text.splitlines()[0].startswith("document,Supplier")
    assert len(r.text.strip().splitlines()) == 25

    # the shared sample workspace was not touched
    shared = (await client.get("/api/v1/w/invoices/extractions/table")).json()
    assert all(not row["values"] for row in shared["rows"])
    assert (await client.post(f"/api/v1/w/invoices/values/{total['id']}/review",
                              json={"action": "approve"})).status_code == 403
