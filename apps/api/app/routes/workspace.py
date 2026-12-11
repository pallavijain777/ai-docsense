import csv
import io
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import text
from sse_starlette.sse import EventSourceResponse

from app.agents.checklist import run_checklist_agent
from app.ask.service import CITES_ONLY_VISIBLE, ask
from app.audit import audit
from app.auth import User, WorkspaceAccess, current_user, editable_workspace, workspace_access
from app.compare.service import compare, explain
from app.config import get_settings
from app.db.session import workspace_session
from app.review.service import ReviewError, review_history, review_queue, review_value
from app.extract.service import extract_document
from app.gateway import BudgetExceeded, ProviderError
from app.ingest.parse import UnsupportedFile, parse_file
from app.ingest.pipeline import ingest_document

router = APIRouter(prefix="/w/{slug}", tags=["workspace"])


@router.get("")
async def workspace_detail(ws: WorkspaceAccess = Depends(workspace_access)):
    async with workspace_session(ws.id) as s:
        fields = [dict(r._mapping) for r in await s.execute(
            text("SELECT id, key, label, type, instructions FROM field_definitions ORDER BY position"))]
        doc_count = (await s.execute(text("SELECT count(*) FROM documents WHERE status = 'ready'"))).scalar_one()
    personas = [{"key": k, "label": v.get("label", k)} for k, v in (ws.settings.get("personas") or {}).items()]
    return {"workspace": {"slug": ws.slug, "name": ws.name, "doc_type": ws.doc_type, "description": ws.description,
                          "is_public_demo": ws.is_public_demo, "role": ws.role, "can_edit": ws.can_edit,
                          "documents": doc_count, "persona": ws.persona, "personas": personas,
                          "agents": ws.settings.get("agents", [])},
            "fields": fields}


# ------------------------------------------------------------------ documents
@router.get("/documents")
async def list_documents(ws: WorkspaceAccess = Depends(workspace_access)):
    async with workspace_session(ws.id) as s:
        rows = await s.execute(text(
            """
            SELECT d.id, d.title, d.filename, d.page_count, d.status, d.licence, d.created_at, d.visibility,
                   (SELECT count(*) FROM security_flags f WHERE f.document_id = d.id) AS security_flags,
                   (SELECT count(*) FROM extracted_values v WHERE v.document_id = d.id
                      AND v.status = 'needs_review') AS needs_review,
                   EXISTS (SELECT 1 FROM extracted_values v WHERE v.document_id = d.id) AS extracted
            FROM documents d ORDER BY d.title
            """))
        return {"documents": [dict(r._mapping) for r in rows]}


@router.post("/documents")
async def upload_document(file: UploadFile, ws: WorkspaceAccess = Depends(editable_workspace),
                          user: User = Depends(current_user)):
    s = get_settings()
    data = await file.read(s.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Files up to {s.max_upload_mb} MB")
    async with workspace_session(ws.id) as db:
        count = (await db.execute(text("SELECT count(*) FROM documents WHERE uploaded_by = :u"),
                                  {"u": user.id})).scalar_one()
    if user.is_demo and count >= s.max_uploads_per_session:
        raise HTTPException(429, f"Guest sessions can upload up to {s.max_uploads_per_session} documents. "
                                 "Create a free account to upload more.")
    if not user.is_demo and count >= s.max_uploads_per_account:
        raise HTTPException(429, f"Free accounts can upload up to {s.max_uploads_per_account} documents per workspace")
    try:
        parsed, _ = parse_file(data, file.filename or "upload")
    except UnsupportedFile as exc:
        raise HTTPException(415, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(422, "Could not read this file") from exc
    if len(parsed.pages) > s.max_upload_pages:
        raise HTTPException(413, f"Documents up to {s.max_upload_pages} pages")
    if len(parsed.full_text.strip()) < 200:
        raise HTTPException(422, "No readable text found (scanned documents are supported in a later version)")
    res = await ingest_document(ws.id, data, file.filename or "upload", uploaded_by=user.id)
    await audit("upload", actor_id=user.id, workspace_id=ws.id, entity_type="document", entity_id=res.document_id,
                details={"pages": res.pages, "chunks": res.children})
    return {"document_id": res.document_id, "created": res.created, "pages": res.pages}


@router.get("/documents/{doc_id}")
async def document_detail(doc_id: UUID, ws: WorkspaceAccess = Depends(workspace_access)):
    async with workspace_session(ws.id) as s:
        d = (await s.execute(text("SELECT id, title, filename, page_count, status, licence, source FROM documents "
                                  "WHERE id = :d"), {"d": doc_id})).first()
    if d is None:
        raise HTTPException(404, "Document not found")
    return {"document": dict(d._mapping)}


@router.get("/documents/{doc_id}/pages/{page_no}")
async def document_page(doc_id: UUID, page_no: int, ws: WorkspaceAccess = Depends(workspace_access)):
    async with workspace_session(ws.id) as s:
        p = (await s.execute(text("SELECT page_no, char_offset, text FROM document_pages "
                                  "WHERE document_id = :d AND page_no = :n"), {"d": doc_id, "n": page_no})).first()
    if p is None:
        raise HTTPException(404, "Page not found")
    return {"page": dict(p._mapping)}


# ------------------------------------------------------------------ ask
class AskIn(BaseModel):
    question: str = Field(min_length=3)


@router.post("/ask")
async def ask_question(body: AskIn, ws: WorkspaceAccess = Depends(workspace_access),
                       user: User = Depends(current_user)):
    if len(body.question) > get_settings().max_question_chars:
        raise HTTPException(422, f"Questions up to {get_settings().max_question_chars} characters")

    async def events():
        async for ev in ask(ws.id, body.question, user_id=user.id):
            if ev.type == "done":
                await audit("ask", actor_id=user.id, workspace_id=ws.id, entity_type="answer",
                            entity_id=ev.data.get("answer_id"), details={"status": ev.data.get("status")})
            yield ev.sse()

    return EventSourceResponse(events())


@router.get("/answers")
async def my_answers(ws: WorkspaceAccess = Depends(workspace_access), user: User = Depends(current_user)):
    async with workspace_session(ws.id) as s:
        rows = await s.execute(text(
            "SELECT id, question, answer_text, status, citations, timings, model, cost_usd, created_at FROM answers "
            "WHERE user_id = :u ORDER BY created_at DESC LIMIT 20"), {"u": user.id})
        return {"answers": [dict(r._mapping) for r in rows]}


class FeedbackIn(BaseModel):
    rating: Literal["up", "down"]
    comment: str | None = Field(default=None, max_length=1000)


@router.post("/answers/{answer_id}/feedback")
async def answer_feedback(answer_id: UUID, body: FeedbackIn, ws: WorkspaceAccess = Depends(workspace_access),
                          user: User = Depends(current_user)):
    """Thumbs up or down on an answer the visitor asked, or on a shared sample answer. One rating per person."""
    comment = (body.comment or "").strip() or None
    async with workspace_session(ws.id) as s:
        allowed = (await s.execute(text(
            f"SELECT 1 FROM answers a WHERE a.id = :a AND (a.user_id = :u OR a.is_featured) AND {CITES_ONLY_VISIBLE}"),
            {"a": answer_id, "u": user.id})).first()
        if allowed is None:
            raise HTTPException(404, "Answer not found")
        await s.execute(text(
            "INSERT INTO answer_feedback (workspace_id, answer_id, user_id, rating, comment) "
            "VALUES (:ws, :a, :u, :r, :c) ON CONFLICT (answer_id, user_id) DO UPDATE "
            "SET rating = EXCLUDED.rating, comment = EXCLUDED.comment, updated_at = now()"),
            {"ws": ws.id, "a": answer_id, "u": user.id, "r": body.rating, "c": comment})
    await audit("answer_feedback", actor_id=user.id, workspace_id=ws.id, entity_type="answer", entity_id=answer_id,
                details={"rating": body.rating})
    return {"ok": True, "rating": body.rating}


@router.get("/answers/featured")
async def featured_answers(ws: WorkspaceAccess = Depends(workspace_access)):
    async with workspace_session(ws.id) as s:
        rows = await s.execute(text(
            "SELECT id, question, answer_text, status, citations, timings, model, cost_usd FROM answers a "
            f"WHERE is_featured AND {CITES_ONLY_VISIBLE} ORDER BY created_at"))
        return {"answers": [dict(r._mapping) for r in rows]}


# ------------------------------------------------------------------ extract
@router.post("/documents/{doc_id}/extract")
async def run_extraction(doc_id: UUID, ws: WorkspaceAccess = Depends(editable_workspace),
                         user: User = Depends(current_user)):
    try:
        summary = await extract_document(ws.id, doc_id, user_id=user.id)
    except BudgetExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    except ProviderError as exc:
        raise HTTPException(502, "The AI service failed. Please try again.") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await audit("extract", actor_id=user.id, workspace_id=ws.id, entity_type="document", entity_id=doc_id,
                details={k: summary[k] for k in ("auto_accepted", "needs_review", "not_found")})
    return summary


@router.get("/extractions/table")
async def extraction_table(ws: WorkspaceAccess = Depends(workspace_access)):
    async with workspace_session(ws.id) as s:
        fields = [dict(r._mapping) for r in await s.execute(
            text("SELECT id, key, label, type FROM field_definitions ORDER BY position"))]
        values = await s.execute(text(
            """
            SELECT v.id, v.document_id, f.key, v.value, v.confidence, v.page, v.quote, v.char_start, v.char_end,
                   v.status
            FROM extracted_values v JOIN field_definitions f ON f.id = v.field_id
            """))
        docs = await s.execute(text("SELECT id, title, page_count FROM documents WHERE status = 'ready' "
                                    "ORDER BY title"))
        rows: dict = {str(d.id): {"document_id": d.id, "title": d.title, "pages": d.page_count, "values": {}}
                      for d in docs}
        for v in values:
            if str(v.document_id) in rows:
                rows[str(v.document_id)]["values"][v.key] = {
                    "id": v.id, "value": v.value, "confidence": v.confidence, "page": v.page, "quote": v.quote,
                    "char_start": v.char_start, "char_end": v.char_end, "status": v.status}
        for c in await s.execute(text("SELECT document_id, label FROM document_checks WHERE status = 'fail'")):
            if str(c.document_id) in rows:
                rows[str(c.document_id)].setdefault("failed_checks", []).append(c.label)
    return {"fields": fields, "rows": list(rows.values())}


@router.get("/extractions/export.csv")
async def export_csv(ws: WorkspaceAccess = Depends(workspace_access), user: User = Depends(current_user)):
    """Reviewed data out: one row per document, one column per field, plus which fields still need review."""
    table = await extraction_table(ws)
    keys = [f["key"] for f in table["fields"]]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["document"] + [f["label"] for f in table["fields"]] + ["needs_review", "failed_checks"])
    for row in table["rows"]:
        vals = row["values"]
        if not vals:
            continue
        cells = []
        for k in keys:
            v = vals.get(k)
            cells.append("" if not v or v["status"] in ("not_found", "rejected") else
                         ("Yes" if v["value"] is True else "No" if v["value"] is False else v["value"]))
        review = [k for k in keys if vals.get(k, {}).get("status") == "needs_review"]
        w.writerow([row["title"]] + cells + ["; ".join(review), "; ".join(row.get("failed_checks", []))])
    await audit("export_csv", actor_id=user.id, workspace_id=ws.id, details={"rows": len(table["rows"])})
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{ws.slug}-extracted.csv"'})


# ------------------------------------------------------------------ review
class ReviewIn(BaseModel):
    action: Literal["approve", "correct", "reject"]
    value: str | None = None
    note: str | None = None


@router.get("/review")
async def get_review_queue(ws: WorkspaceAccess = Depends(workspace_access)):
    return await review_queue(ws.id) | {"history": await review_history(ws.id), "can_edit": ws.can_edit}


@router.post("/values/{value_id}/review")
async def post_review(value_id: UUID, body: ReviewIn, ws: WorkspaceAccess = Depends(editable_workspace),
                      user: User = Depends(current_user)):
    try:
        return await review_value(ws.id, value_id, body.action, user_id=user.id, new_value=body.value, note=body.note)
    except ReviewError as exc:
        raise HTTPException(422, str(exc)) from exc


# ------------------------------------------------------------------ compare
@router.get("/compare")
async def get_compare(ids: str, ws: WorkspaceAccess = Depends(workspace_access)):
    try:
        doc_ids = [UUID(x) for x in ids.split(",") if x]
    except ValueError as exc:
        raise HTTPException(422, "ids must be document ids") from exc
    if len(doc_ids) < 2:
        raise HTTPException(422, "Pick at least two documents")
    return await compare(ws.id, doc_ids)


class ExplainIn(BaseModel):
    ids: list[UUID]


@router.post("/compare/explain")
async def post_compare_explain(body: ExplainIn, ws: WorkspaceAccess = Depends(workspace_access),
                               user: User = Depends(current_user)):
    if len(body.ids) < 2:
        raise HTTPException(422, "Pick at least two documents")
    try:
        return await explain(ws.id, body.ids, user_id=user.id)
    except BudgetExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    except ProviderError as exc:
        raise HTTPException(502, "The AI service failed. Please try again.") from exc


# ------------------------------------------------------------------ tender checklist agent
@router.post("/documents/{doc_id}/checklist")
async def run_checklist(doc_id: UUID, ws: WorkspaceAccess = Depends(editable_workspace),
                        user: User = Depends(current_user)):
    try:
        result = await run_checklist_agent(ws.id, doc_id, user_id=user.id)
    except BudgetExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    await audit("agent_checklist", actor_id=user.id, workspace_id=ws.id, entity_type="document", entity_id=doc_id,
                details={k: result[k] for k in ("status", "items", "unverified", "deadlines", "cost_usd")})
    return result


@router.get("/documents/{doc_id}/checklist")
async def get_checklist(doc_id: UUID, ws: WorkspaceAccess = Depends(workspace_access)):
    async with workspace_session(ws.id) as s:
        doc = (await s.execute(text("SELECT id, title FROM documents WHERE id = :d"), {"d": doc_id})).first()
        if doc is None:
            raise HTTPException(404, "Document not found")
        items = [dict(r._mapping) for r in await s.execute(text(
            "SELECT id, req_ref, level, category, text, quote, page, char_start, char_end, verified, status, owner, "
            "response_note FROM checklist_items WHERE document_id = :d ORDER BY position"), {"d": doc_id})]
        deadlines = [dict(r._mapping) for r in await s.execute(text(
            "SELECT id, kind, due_at, raw, quote, page, char_start, char_end, verified FROM tender_deadlines "
            "WHERE document_id = :d ORDER BY due_at NULLS LAST"), {"d": doc_id})]
        run = (await s.execute(text(
            "SELECT id, status, steps, summary, cost_usd, error, created_at, finished_at FROM agent_runs "
            "WHERE document_id = :d AND agent = 'checklist' ORDER BY created_at DESC LIMIT 1"), {"d": doc_id})).first()
        flags = [dict(r._mapping) for r in await s.execute(text(
            "SELECT kind, excerpt, page, char_start, char_end FROM security_flags WHERE document_id = :d"),
            {"d": doc_id})]
    return {"document": dict(doc._mapping), "items": items, "deadlines": deadlines,
            "run": dict(run._mapping) if run else None, "security_flags": flags, "can_edit": ws.can_edit}


class ChecklistItemIn(BaseModel):
    status: Literal["todo", "in_progress", "done", "not_applicable"] | None = None
    owner: str | None = Field(default=None, max_length=80)
    response_note: str | None = Field(default=None, max_length=2000)


@router.patch("/checklist/{item_id}")
async def update_checklist_item(item_id: UUID, body: ChecklistItemIn, ws: WorkspaceAccess = Depends(editable_workspace),
                                user: User = Depends(current_user)):
    changes = body.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(422, "Nothing to update")
    sets = ", ".join(f"{k} = :{k}" for k in changes)  # keys come from the validated model only
    async with workspace_session(ws.id) as s:
        row = (await s.execute(text(f"UPDATE checklist_items SET {sets} WHERE id = :id RETURNING id, status"),
                               changes | {"id": item_id})).first()
    if row is None:
        raise HTTPException(404, "Checklist item not found")
    await audit("checklist_update", actor_id=user.id, workspace_id=ws.id, entity_type="checklist_item",
                entity_id=item_id, details=changes)
    return {"id": row.id, "status": row.status}


@router.get("/security")
async def security_report(ws: WorkspaceAccess = Depends(workspace_access)):
    async with workspace_session(ws.id) as s:
        rows = await s.execute(text(
            "SELECT f.kind, f.excerpt, f.page, f.char_start, f.char_end, d.id AS document_id, d.title "
            "FROM security_flags f JOIN documents d ON d.id = f.document_id ORDER BY d.title"))
        return {"flags": [dict(r._mapping) for r in rows]}


# ------------------------------------------------------------------ evals (read-only; runs start from the CLI)
@router.get("/evals/runs")
async def eval_runs(ws: WorkspaceAccess = Depends(workspace_access)):
    async with workspace_session(ws.id) as s:
        rows = await s.execute(text("SELECT id, label, config, metrics, cost_usd, created_at FROM eval_runs "
                                    "ORDER BY created_at"))
        return {"runs": [dict(r._mapping) for r in rows]}
