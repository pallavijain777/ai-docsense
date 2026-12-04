"""Workspace business-rule checks, run after extraction and after every review action.

Rules are plain configuration in workspace.settings["checks"], so a new document type needs no code:

  {"rule": "sum_equals", "label": "...", "terms": ["subtotal", "tax_amount"], "total": "total_amount", "tolerance": 0.02}
  {"rule": "date_order", "label": "...", "before": "invoice_date", "after": "due_date"}
  {"rule": "required",   "label": "...", "fields": ["po_number"]}
  {"rule": "unique",     "label": "...", "fields": ["supplier_name", "invoice_number"]}      (across documents)
  {"rule": "outlier",    "label": "...", "field": "total_amount", "group_by": "supplier_name", "factor": 4,
   "direction": "high"}   (high | low | both)

A failing check sends the fields involved to the review queue (if they were auto-accepted).
"""

import json
import re
import statistics
from collections import defaultdict
from uuid import UUID

from sqlalchemy import text

from app.db.session import platform_session, workspace_session

ACTIVE = ("auto_accepted", "needs_review", "approved", "corrected")


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _norm_key(v) -> str:
    return "".join(ch for ch in str(v).lower() if ch.isalnum())


async def run_checks(workspace_id: UUID) -> dict:
    async with platform_session() as s:
        settings = (await s.execute(text("SELECT settings FROM workspaces WHERE id = :id"),
                                    {"id": workspace_id})).scalar_one() or {}
    rules = settings.get("checks") or []
    if not rules:
        return {"checks": 0, "failed": 0}

    async with workspace_session(workspace_id) as s:
        rows = await s.execute(text(
            "SELECT v.document_id, f.key, v.value, v.status FROM extracted_values v "
            "JOIN field_definitions f ON f.id = v.field_id"))
        values: dict[UUID, dict] = defaultdict(dict)
        for r in rows:
            if r.status in ACTIVE:
                values[r.document_id][r.key] = r.value
        titles = {r.id: r.title for r in await s.execute(text("SELECT id, title FROM documents"))}

    results: list[dict] = []

    def add(doc, rule, status, message, fields, related=None):
        results.append({"doc": doc, "rule": rule["rule"], "label": rule["label"], "status": status,
                        "message": message, "fields": fields, "related": related})

    for rule in rules:
        kind = rule["rule"]
        if kind in ("sum_equals", "date_order", "required"):
            for doc, vals in values.items():
                if kind == "sum_equals":
                    terms = [_num(vals.get(k)) for k in rule["terms"]]
                    total = _num(vals.get(rule["total"]))
                    fields = rule["terms"] + [rule["total"]]
                    if total is None or any(t is None for t in terms):
                        add(doc, rule, "skipped", "Not all amounts were extracted.", fields)
                        continue
                    diff = round(total - sum(terms), 2)  # type: ignore[arg-type]
                    ok = abs(diff) <= rule.get("tolerance", 0.02)
                    add(doc, rule, "pass" if ok else "fail",
                        "" if ok else f"Total is {diff:+,.2f} away from the sum of {', '.join(rule['terms'])}.", fields)
                elif kind == "date_order":
                    a, b = vals.get(rule["before"]), vals.get(rule["after"])
                    fields = [rule["before"], rule["after"]]
                    iso = re.compile(r"^\d{4}-\d{2}-\d{2}")
                    if not (isinstance(a, str) and isinstance(b, str) and iso.match(a) and iso.match(b)):
                        add(doc, rule, "skipped", "Dates missing or not in a standard format.", fields)
                        continue
                    ok = a[:16] <= b[:16]  # works for "YYYY-MM-DD" and "YYYY-MM-DD HH:MM"
                    add(doc, rule, "pass" if ok else "fail", "" if ok else f"{rule['after']} ({b}) is before "
                        f"{rule['before']} ({a}).", fields)
                else:
                    missing = [k for k in rule["fields"] if vals.get(k) in (None, "")]
                    add(doc, rule, "fail" if missing else "pass",
                        f"Missing: {', '.join(missing)}." if missing else "", rule["fields"])
        elif kind == "unique":
            seen: dict[tuple, UUID] = {}
            for doc in sorted(values, key=lambda d: titles.get(d, "")):
                vals = values[doc]
                key = tuple(_norm_key(vals.get(k, "")) for k in rule["fields"])
                if not all(key):
                    add(doc, rule, "skipped", "Identifying fields missing.", rule["fields"])
                    continue
                if key in seen:
                    add(doc, rule, "fail", f"Same {' + '.join(rule['fields'])} as “{titles.get(seen[key], '')}”.",
                        rule["fields"], seen[key])
                else:
                    seen[key] = doc
                    add(doc, rule, "pass", "", rule["fields"])
        elif kind == "outlier":
            groups: dict[str, list[tuple[UUID, float]]] = defaultdict(list)
            for doc, vals in values.items():
                n = _num(vals.get(rule["field"]))
                if n is not None:
                    groups[_norm_key(vals.get(rule.get("group_by", ""), "all"))].append((doc, n))
            factor = rule.get("factor", 4)
            direction = rule.get("direction", "high")  # high | low | both
            for members in groups.values():
                if len(members) < 3:
                    for doc, _ in members:
                        add(doc, rule, "skipped", "Not enough history to judge.", [rule["field"]])
                    continue
                for doc, n in members:
                    others = [m for d, m in members if d != doc]
                    med = statistics.median(others)
                    too_high = direction in ("high", "both") and n > med * factor
                    too_low = direction in ("low", "both") and n < med / factor
                    ok = med <= 0 or not (too_high or too_low)
                    add(doc, rule, "pass" if ok else "fail",
                        "" if ok else f"{n:,.2f} is unusual: typical is about {med:,.2f}.", [rule["field"]])

    async with workspace_session(workspace_id) as s:
        await s.execute(text("DELETE FROM document_checks"))
        if results:
            await s.execute(
                text("INSERT INTO document_checks (workspace_id, document_id, rule, label, status, message, fields, "
                     "related_document_id) VALUES (:ws, :doc, :rule, :label, :status, :msg, CAST(:fields AS jsonb), :rel)"),
                [{"ws": workspace_id, "doc": r["doc"], "rule": r["rule"], "label": r["label"], "status": r["status"],
                  "msg": r["message"], "fields": json.dumps(r["fields"]), "rel": r["related"]} for r in results])
        # failing checks pull their fields into the review queue: auto-accepted values to be confirmed, and
        # missing ones so a person either enters the value or confirms it really isn't on the document
        for r in results:
            if r["status"] == "fail":
                await s.execute(text(
                    "UPDATE extracted_values v SET status = 'needs_review' FROM field_definitions f "
                    "WHERE f.id = v.field_id AND v.document_id = :doc AND f.key = ANY(:keys) "
                    "AND v.status IN ('auto_accepted', 'not_found')"), {"doc": r["doc"], "keys": r["fields"]})
    return {"checks": len(results), "failed": sum(r["status"] == "fail" for r in results)}
