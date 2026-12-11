"""Copy a sample workspace's documents (and any extracted values) into a visitor's private sandbox.

Visitors can then review, correct and export without changing the shared demo. Nothing is re-embedded or
re-extracted, so the copy costs no AI money. Reads run under the template's row-level security scope and writes
under the sandbox's, so the copy never needs elevated database rights.
"""

import json
import uuid
from uuid import UUID

from sqlalchemy import text

from app.db.session import workspace_session


async def copy_samples(template_id: UUID, sandbox_id: UUID) -> int:
    async with workspace_session(template_id) as s:
        docs = list(await s.execute(text(
            "SELECT id, title, filename, mime, sha256, page_count, status, source, licence, visibility FROM documents "
            "WHERE uploaded_by IS NULL AND status = 'ready'")))
        doc_ids = [d.id for d in docs]
        pages = list(await s.execute(text(
            "SELECT document_id, page_no, char_offset, text FROM document_pages WHERE document_id = ANY(:ids)"),
            {"ids": doc_ids}))
        chunks = list(await s.execute(text(
            "SELECT id, document_id, parent_id, kind, ordinal, page_start, page_end, char_start, char_end, text, "
            "token_count, embedding, context FROM chunks WHERE document_id = ANY(:ids) ORDER BY kind DESC"),  # parents first
            {"ids": doc_ids}))
        src_fields = {r.id: r.key for r in await s.execute(text("SELECT id, key FROM field_definitions"))}
        values = list(await s.execute(text(
            "SELECT document_id, field_id, value, confidence, page, quote, char_start, char_end, status "
            "FROM extracted_values WHERE document_id = ANY(:ids)"), {"ids": doc_ids}))
        checklist = list(await s.execute(text(
            "SELECT document_id, req_ref, level, category, text, quote, page, char_start, char_end, verified, position "
            "FROM checklist_items WHERE document_id = ANY(:ids)"), {"ids": doc_ids}))
        deadlines = list(await s.execute(text(
            "SELECT document_id, kind, due_at, raw, quote, page, char_start, char_end, verified "
            "FROM tender_deadlines WHERE document_id = ANY(:ids)"), {"ids": doc_ids}))
        flags = list(await s.execute(text(
            "SELECT document_id, kind, excerpt, page, char_start, char_end FROM security_flags "
            "WHERE document_id = ANY(:ids)"), {"ids": doc_ids}))

    doc_map = {d.id: uuid.uuid4() for d in docs}
    chunk_map = {c.id: uuid.uuid4() for c in chunks}
    async with workspace_session(sandbox_id) as s:
        dst_fields = {r.key: r.id for r in await s.execute(text("SELECT id, key FROM field_definitions"))}
        if docs:
            await s.execute(text(
                "INSERT INTO documents (id, workspace_id, title, filename, mime, sha256, page_count, status, source, "
                "licence, visibility) VALUES (:id, :ws, :title, :filename, :mime, :sha, :pages, :status, :source, "
                ":licence, :vis)"),
                [{"id": doc_map[d.id], "ws": sandbox_id, "title": d.title, "filename": d.filename, "mime": d.mime,
                  "sha": d.sha256, "pages": d.page_count, "status": d.status, "source": d.source,
                  "licence": d.licence, "vis": d.visibility} for d in docs])
        if pages:
            await s.execute(text(
                "INSERT INTO document_pages (document_id, workspace_id, page_no, char_offset, text) "
                "VALUES (:doc, :ws, :no, :off, :text)"),
                [{"doc": doc_map[p.document_id], "ws": sandbox_id, "no": p.page_no, "off": p.char_offset,
                  "text": p.text} for p in pages])
        for kind in ("parent", "child"):
            rows = [{"id": chunk_map[c.id], "ws": sandbox_id, "doc": doc_map[c.document_id],
                     "parent": chunk_map.get(c.parent_id) if c.parent_id else None, "kind": c.kind, "ord": c.ordinal,
                     "ps": c.page_start, "pe": c.page_end, "cs": c.char_start, "ce": c.char_end, "text": c.text,
                     "tok": c.token_count, "emb": c.embedding, "ctx": c.context} for c in chunks if c.kind == kind]
            if rows:
                await s.execute(text(
                    "INSERT INTO chunks (id, workspace_id, document_id, parent_id, kind, ordinal, page_start, page_end, "
                    "char_start, char_end, text, token_count, embedding, context) VALUES (:id, :ws, :doc, :parent, :kind, "
                    ":ord, :ps, :pe, :cs, :ce, :text, :tok, :emb, :ctx)"), rows)
        if values:
            run_ids = {}
            for d in {v.document_id for v in values}:
                run_ids[d] = (await s.execute(text(
                    "INSERT INTO extraction_runs (workspace_id, document_id, status, model) "
                    "VALUES (:ws, :doc, 'done', 'copied from sample') RETURNING id"),
                    {"ws": sandbox_id, "doc": doc_map[d]})).scalar_one()
            await s.execute(text(
                "INSERT INTO extracted_values (run_id, workspace_id, document_id, field_id, value, confidence, page, "
                "quote, char_start, char_end, status) VALUES (:run, :ws, :doc, :field, CAST(:value AS jsonb), :conf, "
                ":page, :quote, :cs, :ce, :status)"),
                [{"run": run_ids[v.document_id], "ws": sandbox_id, "doc": doc_map[v.document_id],
                  "field": dst_fields[src_fields[v.field_id]], "value": json.dumps(v.value), "conf": v.confidence,
                  "page": v.page, "quote": v.quote, "cs": v.char_start, "ce": v.char_end, "status": v.status}
                 for v in values if src_fields.get(v.field_id) in dst_fields])
        if checklist:
            await s.execute(text(
                "INSERT INTO checklist_items (workspace_id, document_id, req_ref, level, category, text, quote, page, "
                "char_start, char_end, verified, position) VALUES (:ws, :doc, :ref, :level, :cat, :text, :quote, :page, "
                ":cs, :ce, :verified, :pos)"),
                [{"ws": sandbox_id, "doc": doc_map[c.document_id], "ref": c.req_ref, "level": c.level,
                  "cat": c.category, "text": c.text, "quote": c.quote, "page": c.page, "cs": c.char_start,
                  "ce": c.char_end, "verified": c.verified, "pos": c.position} for c in checklist])
        if deadlines:
            await s.execute(text(
                "INSERT INTO tender_deadlines (workspace_id, document_id, kind, due_at, raw, quote, page, char_start, "
                "char_end, verified) VALUES (:ws, :doc, :kind, :due, :raw, :quote, :page, :cs, :ce, :verified)"),
                [{"ws": sandbox_id, "doc": doc_map[d.document_id], "kind": d.kind, "due": d.due_at, "raw": d.raw,
                  "quote": d.quote, "page": d.page, "cs": d.char_start, "ce": d.char_end, "verified": d.verified}
                 for d in deadlines])
        if flags:
            await s.execute(text(
                "INSERT INTO security_flags (workspace_id, document_id, kind, excerpt, page, char_start, char_end) "
                "VALUES (:ws, :doc, :kind, :ex, :page, :cs, :ce)"),
                [{"ws": sandbox_id, "doc": doc_map[f.document_id], "kind": f.kind, "ex": f.excerpt, "page": f.page,
                  "cs": f.char_start, "ce": f.char_end} for f in flags])
    if values:
        from app.extract.checks import run_checks

        await run_checks(sandbox_id)
    return len(docs)
