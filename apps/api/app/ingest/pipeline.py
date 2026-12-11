"""Ingest one document into a workspace: parse → pages → parent/child chunks → embeddings."""

import hashlib
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text

from app.config import get_settings
from app.db.session import workspace_session
from app.ingest.chunk import chunk_document, estimate_tokens
from app.ingest.context import context_line, search_text
from app.ingest.models import embed_passages
from app.ingest.parse import page_for_offset, parse_file
from app.security.injection import scan


@dataclass
class IngestResult:
    document_id: UUID
    created: bool
    pages: int
    parents: int
    children: int


async def ingest_document(
    workspace_id: UUID,
    data: bytes,
    filename: str,
    *,
    title: str | None = None,
    source: str | None = None,
    licence: str | None = None,
    uploaded_by: UUID | None = None,
) -> IngestResult:
    settings = get_settings()
    sha = hashlib.sha256(data).hexdigest()

    async with workspace_session(workspace_id) as s:
        existing = (
            await s.execute(
                text("SELECT id, page_count, status FROM documents WHERE sha256 = :h"), {"h": sha}
            )
        ).first()
        if existing and existing.status == "ready":
            return IngestResult(existing.id, False, existing.page_count, 0, 0)

    parsed, mime = parse_file(data, filename)
    parents = chunk_document(parsed, settings.parent_chunk_tokens, settings.child_chunk_tokens)
    children = [c for p in parents for c in p.children]
    doc_title = title or filename.rsplit(".", 1)[0]
    context_lines = [context_line(doc_title, parsed.full_text, c.start) for c in children]
    vectors = await embed_passages([search_text(ctx, c.text) for ctx, c in zip(context_lines, children)])
    contexts = iter(context_lines)

    async with workspace_session(workspace_id) as s:
        if existing:  # a previous failed or partial attempt: start clean
            await s.execute(text("DELETE FROM documents WHERE id = :id"), {"id": existing.id})
        doc_id = (
            await s.execute(
                text(
                    """
                    INSERT INTO documents (workspace_id, title, filename, mime, sha256, page_count, status,
                                           source, licence, uploaded_by)
                    VALUES (:ws, :title, :filename, :mime, :sha, :pages, 'ready', :source, :licence, :by)
                    RETURNING id
                    """
                ),
                {"ws": workspace_id, "title": doc_title, "filename": filename,
                 "mime": mime, "sha": sha, "pages": len(parsed.pages), "source": source,
                 "licence": licence, "by": uploaded_by},
            )
        ).scalar_one()

        await s.execute(
            text(
                "INSERT INTO document_pages (document_id, workspace_id, page_no, char_offset, text) "
                "VALUES (:doc, :ws, :no, :off, :text)"
            ),
            [{"doc": doc_id, "ws": workspace_id, "no": p.page_no, "off": p.char_offset, "text": p.text}
             for p in parsed.pages],
        )

        findings = scan(parsed.full_text)
        if findings:
            await s.execute(
                text("INSERT INTO security_flags (workspace_id, document_id, kind, excerpt, page, char_start, char_end) "
                     "VALUES (:ws, :doc, 'prompt_injection', :ex, :page, :cs, :ce)"),
                [{"ws": workspace_id, "doc": doc_id, "ex": f.excerpt[:1000], "page": page_for_offset(parsed.pages, f.start),
                  "cs": f.start, "ce": f.end} for f in findings])

        vec_iter = iter(vectors)
        for pi, parent in enumerate(parents):
            parent_id = (
                await s.execute(
                    text(
                        """
                        INSERT INTO chunks (workspace_id, document_id, kind, ordinal, page_start, page_end,
                                            char_start, char_end, text, token_count, context)
                        VALUES (:ws, :doc, 'parent', :ord, :ps, :pe, :cs, :ce, :text, :tok, :ctx) RETURNING id
                        """
                    ),
                    {"ws": workspace_id, "doc": doc_id, "ord": pi, "ps": parent.page_start,
                     "pe": parent.page_end, "cs": parent.start, "ce": parent.end, "text": parent.text,
                     "tok": estimate_tokens(parent.text), "ctx": doc_title},
                )
            ).scalar_one()
            rows = []
            for ci, child in enumerate(parent.children):
                rows.append(
                    {"ws": workspace_id, "doc": doc_id, "parent": parent_id, "ord": ci,
                     "ps": child.page_start, "pe": child.page_end, "cs": child.start, "ce": child.end,
                     "text": child.text, "tok": estimate_tokens(child.text), "emb": next(vec_iter),
                     "ctx": next(contexts)}
                )
            if rows:
                await s.execute(
                    text(
                        """
                        INSERT INTO chunks (workspace_id, document_id, parent_id, kind, ordinal, page_start,
                                            page_end, char_start, char_end, text, token_count, embedding, context)
                        VALUES (:ws, :doc, :parent, 'child', :ord, :ps, :pe, :cs, :ce, :text, :tok, :emb, :ctx)
                        """
                    ),
                    rows,
                )

    return IngestResult(doc_id, True, len(parsed.pages), len(parents), len(children))
