"""Custom workspaces: any document type, fields and rules defined by the owner, no code."""

import json

import httpx
import pytest

from app.gateway.providers import FakeProvider
from app.main import app
from tests.test_api import _login, client  # noqa: F401  (shared fixture)

pytestmark = pytest.mark.db

LEASE = (
    "COMMERCIAL LEASE AGREEMENT\n\nThis lease is made between Harbour Properties Ltd (Landlord) and Blue Fern Cafe "
    "Ltd (Tenant) for the premises at 12 Quay Street. The term starts on 2026-03-01 and ends on 2031-02-28. "
    "The annual rent is GBP 48,000, payable quarterly in advance. A deposit of GBP 12,000 is held by the Landlord. "
    "The Tenant may break the lease on the third anniversary with six months notice.\n"
)

FIELDS = [
    {"key": "landlord", "label": "Landlord", "type": "text", "instructions": "Landlord company name.",
     "required": True},
    {"key": "start_date", "label": "Start date", "type": "date", "instructions": "YYYY-MM-DD."},
    {"key": "end_date", "label": "End date", "type": "date", "instructions": "YYYY-MM-DD."},
    {"key": "annual_rent", "label": "Annual rent", "type": "money", "instructions": "Number only."},
    {"key": "break_clause", "label": "Break clause", "type": "enum", "instructions": "Whether a break exists.",
     "enum_values": ["Yes", "No"]},
]


async def test_custom_workspace_end_to_end(client):  # noqa: F811
    await _login(client)
    r = await client.post("/api/v1/sandbox", json={"template": "custom", "doc_type": "Commercial leases"})
    assert r.status_code == 200, r.text
    slug = r.json()["slug"]
    detail = (await client.get(f"/api/v1/w/{slug}")).json()
    assert detail["fields"] == [] and detail["workspace"]["doc_type"] == "Commercial leases"
    assert detail["workspace"]["agents"] == []

    doc_id = (await client.post(f"/api/v1/w/{slug}/documents",
                                files={"file": ("lease.txt", LEASE.encode())})).json()["document_id"]

    # AI suggestion is cleaned up: bad keys fixed, duplicate keys renamed, one-choice enums become text
    FakeProvider.responder = lambda req: json.dumps({"doc_type": "Commercial lease", "fields": [
        {"key": "Landlord Name", "label": "Landlord", "type": "text", "instructions": "x", "enum_values": [],
         "required": True},
        {"key": "landlord_name", "label": "Landlord (again)", "type": "text", "instructions": "x",
         "enum_values": [], "required": False},
        {"key": "1st_rent", "label": "Rent", "type": "money", "instructions": "x", "enum_values": [],
         "required": False},
        {"key": "status", "label": "Status", "type": "enum", "instructions": "x", "enum_values": ["Active"],
         "required": False},
    ]})
    s = (await client.post(f"/api/v1/w/{slug}/schema/suggest", json={"document_id": doc_id})).json()
    assert [f["key"] for f in s["fields"]] == ["landlord_name", "landlord_name_2", "f_1st_rent", "status"]
    assert s["fields"][3]["type"] == "text" and s["doc_type"] == "Commercial lease"

    rules = [{"rule": "date_order", "before": "start_date", "after": "end_date"}]
    r = await client.put(f"/api/v1/w/{slug}/schema", json={"fields": FIELDS, "checks": rules})
    assert r.status_code == 200, r.text
    assert r.json()["rules"] == 2  # date order + the generated "required" rule
    schema = (await client.get(f"/api/v1/w/{slug}/schema")).json()
    assert schema["can_configure"] and [f["key"] for f in schema["fields"]] == [f["key"] for f in FIELDS]
    assert schema["checks"][0]["label"] == "Start date is on or before End date"

    # extraction uses the custom fields; the date rule passes on the real dates
    FakeProvider.responder = lambda req: json.dumps({"fields": [
        {"key": "landlord", "found": True, "value": "Harbour Properties Ltd", "quote": "Harbour Properties Ltd",
         "page": 1, "certainty": "high"},
        {"key": "start_date", "found": True, "value": "2026-03-01", "quote": "starts on 2026-03-01", "page": 1,
         "certainty": "high"},
        {"key": "end_date", "found": True, "value": "2031-02-28", "quote": "ends on 2031-02-28", "page": 1,
         "certainty": "high"},
        {"key": "annual_rent", "found": True, "value": "48000", "quote": "annual rent is GBP 48,000", "page": 1,
         "certainty": "high"},
        {"key": "break_clause", "found": True, "value": "Yes", "quote": "may break the lease", "page": 1,
         "certainty": "medium"},
    ]})
    r = await client.post(f"/api/v1/w/{slug}/documents/{doc_id}/extract")
    assert r.status_code == 200, r.text
    assert r.json()["checks_failed"] == 0
    table = (await client.get(f"/api/v1/w/{slug}/extractions/table")).json()
    assert table["rows"][0]["values"]["annual_rent"]["value"] == 48000

    # renaming keeps values; changing a type clears that field's value; removing a field drops it
    edited = [f | ({"label": "Landlord company"} if f["key"] == "landlord" else {}) for f in FIELDS[:4]]
    edited[3] = edited[3] | {"type": "text"}
    r = await client.put(f"/api/v1/w/{slug}/schema", json={"fields": edited, "checks": rules})
    assert r.status_code == 200, r.text
    vals = (await client.get(f"/api/v1/w/{slug}/extractions/table")).json()["rows"][0]["values"]
    assert vals["landlord"]["value"] == "Harbour Properties Ltd"
    assert "annual_rent" not in vals and "break_clause" not in vals


async def test_schema_validation_and_permissions(client):  # noqa: F811
    await _login(client)
    slug = (await client.post("/api/v1/sandbox", json={"template": "custom", "doc_type": "CVs"})).json()["slug"]

    bad_rule = [{"rule": "date_order", "before": "landlord", "after": "end_date"}]
    r = await client.put(f"/api/v1/w/{slug}/schema", json={"fields": FIELDS, "checks": bad_rule})
    assert r.status_code == 422 and "date" in r.json()["detail"]
    no_choices = [FIELDS[0], FIELDS[4] | {"enum_values": []}]
    assert (await client.put(f"/api/v1/w/{slug}/schema", json={"fields": no_choices})).status_code == 422
    dupes = [FIELDS[0], FIELDS[0]]
    assert (await client.put(f"/api/v1/w/{slug}/schema", json={"fields": dupes})).status_code == 422
    bad_key = [FIELDS[0] | {"key": "Drop Table"}]
    assert (await client.put(f"/api/v1/w/{slug}/schema", json={"fields": bad_key})).status_code == 422

    # samples: anyone can read the configuration, nobody can change it
    sample = (await client.get("/api/v1/w/invoices/schema")).json()
    assert not sample["can_configure"] and len(sample["fields"]) > 0
    assert (await client.put("/api/v1/w/invoices/schema", json={"fields": FIELDS})).status_code == 403

    # another visitor can't see or change someone else's workspace
    other = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    async with other:
        other.created_users = client.created_users  # type: ignore[attr-defined]
        await _login(other)
        assert (await other.get(f"/api/v1/w/{slug}/schema")).status_code == 404
        assert (await other.put(f"/api/v1/w/{slug}/schema", json={"fields": FIELDS})).status_code == 404
