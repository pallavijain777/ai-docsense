"""Human review: the queue of uncertain values and failed checks, and the approve / correct / reject actions.

Every action is stored in `reviews` (old and new value, who, when, note) and in the audit log, then the
workspace checks run again, so fixing a total immediately clears (or keeps) the "doesn't add up" flag.
"""

import json
from typing import Literal
from uuid import UUID

from sqlalchemy import text

from app.audit import audit
from app.db.session import workspace_session
from app.extract.checks import run_checks
from app.extract.service import normalise

Action = Literal["approve", "correct", "reject"]
STATUS_AFTER = {"approve": "approved", "correct": "corrected", "reject": "rejected"}


class ReviewError(ValueError):
    pass


async def review_queue(workspace_id: UUID) -> dict:
    async with workspace_session(workspace_id) as s:
        values = await s.execute(text(
            """
            SELECT v.id, v.document_id, d.title AS document_title, f.key, f.label, f.type, v.value, v.confidence,
                   v.page, v.quote, v.char_start, v.char_end, v.status
            FROM extracted_values v
            JOIN field_definitions f ON f.id = v.field_id
            JOIN documents d ON d.id = v.document_id
            WHERE v.status = 'needs_review'
            ORDER BY d.title, f.position
            """))
        checks = await s.execute(text(
            """
            SELECT c.id, c.document_id, d.title AS document_title, c.rule, c.label, c.message, c.fields,
                   c.related_document_id, rd.title AS related_title,
                   NOT EXISTS (
                     SELECT 1 FROM extracted_values v JOIN field_definitions f ON f.id = v.field_id
                     WHERE v.document_id = c.document_id AND f.key IN (SELECT jsonb_array_elements_text(c.fields))
                       AND v.status = 'needs_review') AS resolved
            FROM document_checks c
            JOIN documents d ON d.id = c.document_id
            LEFT JOIN documents rd ON rd.id = c.related_document_id
            WHERE c.status = 'fail'
            ORDER BY d.title, c.label
            """))
        reviewed = (await s.execute(text("SELECT count(*) FROM reviews"))).scalar_one()
        return {"values": [dict(r._mapping) for r in values], "checks": [dict(r._mapping) for r in checks],
                "reviewed": reviewed}


async def review_value(workspace_id: UUID, value_id: UUID, action: Action, *, user_id: UUID,
                       new_value: str | None = None, note: str | None = None) -> dict:
    if action not in STATUS_AFTER:
        raise ReviewError("Unknown action")
    async with workspace_session(workspace_id) as s:
        row = (await s.execute(text(
            "SELECT v.id, v.value, v.status, v.document_id, f.type, f.key FROM extracted_values v "
            "JOIN field_definitions f ON f.id = v.field_id WHERE v.id = :id FOR UPDATE"), {"id": value_id})).first()
        if row is None:
            raise ReviewError("Value not found")
        stored = row.value
        if action == "correct":
            if new_value is None or not new_value.strip():
                raise ReviewError("A corrected value is required")
            stored = normalise(row.type, new_value)
        await s.execute(
            text("UPDATE extracted_values SET status = :st, value = CAST(:v AS jsonb), "
                 "confidence = CASE WHEN :st = 'rejected' THEN confidence ELSE 1.0 END WHERE id = :id"),
            {"st": STATUS_AFTER[action], "v": json.dumps(stored), "id": value_id})
        await s.execute(
            text("INSERT INTO reviews (value_id, workspace_id, reviewer_id, action, old_value, new_value, note) "
                 "VALUES (:vid, :ws, :u, :a, CAST(:old AS jsonb), CAST(:new AS jsonb), :note)"),
            {"vid": value_id, "ws": workspace_id, "u": user_id, "a": action, "old": json.dumps(row.value),
             "new": json.dumps(stored), "note": (note or "")[:500] or None})
    checks = await run_checks(workspace_id)
    await audit(f"review_{action}", actor_id=user_id, workspace_id=workspace_id, entity_type="extracted_value",
                entity_id=value_id, details={"field": row.key, "old": row.value, "new": stored})
    return {"status": STATUS_AFTER[action], "value": stored, "checks_failed": checks["failed"]}


async def review_history(workspace_id: UUID, limit: int = 30) -> list[dict]:
    async with workspace_session(workspace_id) as s:
        rows = await s.execute(text(
            """
            SELECT r.created_at, r.action, r.old_value, r.new_value, r.note, f.label, d.title AS document_title
            FROM reviews r
            JOIN extracted_values v ON v.id = r.value_id
            JOIN field_definitions f ON f.id = v.field_id
            JOIN documents d ON d.id = v.document_id
            ORDER BY r.created_at DESC LIMIT :n
            """), {"n": limit})
        return [dict(r._mapping) for r in rows]
