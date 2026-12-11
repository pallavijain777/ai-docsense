"""Retrieval: vector search + Postgres full-text search, merged with reciprocal rank fusion, then reranked.

Modes (used by the eval before/after chart):
  vector         vector search only
  hybrid         vector + full-text, fused
  hybrid_rerank  hybrid, then a local cross-encoder reranks the candidates (default)

Children are what we match on; results are grouped by parent section, which is what the model reads.
Row-level security limits every query to the current workspace.
"""

import re
import time
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.ingest.context import search_text
from app.ingest.models import embed_query, rerank
from app.search.scope import scope_documents

Mode = Literal["vector", "hybrid", "hybrid_rerank"]
RRF_K = 60
READ_ALL_CHARS = 40_000  # up to this much text (at most ~25k tokens, a fraction of a cent) the model reads everything
READ_ALL_SECTIONS = 60
RERANK_CONTEXT = True  # the reranker also sees each chunk's context line
_WORD = re.compile(r"[A-Za-z0-9]{2,}")


@dataclass
class Candidate:
    child_id: UUID
    parent_id: UUID
    document_id: UUID
    text: str
    page_start: int
    page_end: int
    char_start: int
    char_end: int
    context: str | None = None
    vector_rank: int | None = None
    fts_rank: int | None = None
    fused: float = 0.0
    rerank_score: float | None = None


@dataclass
class Context:
    """A parent section handed to the model, with the child matches that led to it."""

    parent_id: UUID
    document_id: UUID
    document_title: str
    text: str
    page_start: int
    page_end: int
    char_start: int
    score: float
    matches: list[Candidate] = field(default_factory=list)
    fields: list | None = None  # set when this source is a document's extracted fields, not a passage (ask/fields.py)


@dataclass
class RetrievalResult:
    contexts: list[Context]
    candidates: list[Candidate]
    top_score: float | None
    timings_ms: dict[str, int]
    scoped_to: list[UUID] | None = None


def _or_query(question: str) -> str:
    words = list(dict.fromkeys(w.lower() for w in _WORD.findall(question)))[:24]
    return " | ".join(words)


async def _vector(session: AsyncSession, qvec, k: int, docs: list[UUID] | None) -> list[Candidate]:
    await session.execute(text("SET LOCAL hnsw.ef_search = 100"))
    rows = await session.execute(
        text(
            """
            SELECT id, parent_id, document_id, text, page_start, page_end, char_start, char_end, context
            FROM chunks
            WHERE kind = 'child' AND (CAST(:docs AS uuid[]) IS NULL OR document_id = ANY(CAST(:docs AS uuid[])))
            ORDER BY embedding <=> :q
            LIMIT :k
            """
        ),
        {"q": qvec, "k": k, "docs": docs},
    )
    return [Candidate(r.id, r.parent_id, r.document_id, r.text, r.page_start, r.page_end, r.char_start,
                      r.char_end, r.context, vector_rank=i) for i, r in enumerate(rows, start=1)]


async def _fulltext(session: AsyncSession, question: str, k: int, docs: list[UUID] | None) -> list[Candidate]:
    q = _or_query(question)
    if not q:
        return []
    rows = await session.execute(
        text(
            """
            SELECT id, parent_id, document_id, text, page_start, page_end, char_start, char_end, context
            FROM chunks, to_tsquery('english', :q) query
            WHERE kind = 'child' AND tsv @@ query AND (CAST(:docs AS uuid[]) IS NULL OR document_id = ANY(CAST(:docs AS uuid[])))
            ORDER BY ts_rank_cd(tsv, query) DESC
            LIMIT :k
            """
        ),
        {"q": q, "k": k, "docs": docs},
    )
    return [Candidate(r.id, r.parent_id, r.document_id, r.text, r.page_start, r.page_end, r.char_start,
                      r.char_end, r.context, fts_rank=i) for i, r in enumerate(rows, start=1)]


def _fuse(vector: list[Candidate], fts: list[Candidate]) -> list[Candidate]:
    merged: dict[UUID, Candidate] = {}
    for c in vector:
        merged[c.child_id] = c
    for c in fts:
        if c.child_id in merged:
            merged[c.child_id].fts_rank = c.fts_rank
        else:
            merged[c.child_id] = c
    for c in merged.values():
        c.fused = sum(1.0 / (RRF_K + r) for r in (c.vector_rank, c.fts_rank) if r is not None)
    return sorted(merged.values(), key=lambda c: c.fused, reverse=True)


async def retrieve(
    session: AsyncSession,
    question: str,
    *,
    mode: Mode = "hybrid_rerank",
    top_k: int | None = None,
    document_ids: list[UUID] | None = None,
    scope: bool = True,
) -> RetrievalResult:
    settings = get_settings()
    n = settings.search_candidates
    top_k = top_k or settings.rerank_top_k
    timings: dict[str, int] = {}

    if document_ids is None and scope:
        document_ids = await scope_documents(session, question)

    t = time.perf_counter()
    qvec = await embed_query(question)
    timings["embed"] = int((time.perf_counter() - t) * 1000)

    t = time.perf_counter()
    vector = await _vector(session, qvec, n, document_ids)
    if mode == "vector":
        candidates = vector
        for c in candidates:
            c.fused = 1.0 / (RRF_K + (c.vector_rank or n))
    else:
        fts = await _fulltext(session, question, n, document_ids)
        candidates = _fuse(vector, fts)
    timings["search"] = int((time.perf_counter() - t) * 1000)

    candidates = candidates[: max(settings.rerank_candidates, top_k)]
    top_score: float | None = None
    if mode == "hybrid_rerank" and candidates:
        t = time.perf_counter()
        scores = await rerank(question, [search_text(c.context, c.text) if RERANK_CONTEXT else c.text
                                         for c in candidates])
        for c, s in zip(candidates, scores):
            c.rerank_score = s
        candidates.sort(key=lambda c: c.rerank_score or 0.0, reverse=True)
        top_score = candidates[0].rerank_score
        timings["rerank"] = int((time.perf_counter() - t) * 1000)

    contexts = await _to_contexts(session, candidates[: top_k * 2], top_k)
    return RetrievalResult(contexts=contexts, candidates=candidates, top_score=top_score, timings_ms=timings,
                           scoped_to=document_ids)


async def read_all(session: AsyncSession) -> list[Context] | None:
    """Every section the viewer may see, oldest document first, or None if that is too much to read in one go."""
    size = (await session.execute(text(
        "SELECT count(*) AS n, coalesce(sum(length(c.text)), 0) AS chars FROM chunks c "
        "JOIN documents d ON d.id = c.document_id WHERE c.kind = 'parent' AND d.status = 'ready'"))).one()
    if not 0 < size.n <= READ_ALL_SECTIONS or size.chars > READ_ALL_CHARS:
        return None
    rows = await session.execute(text(
        "SELECT c.id, c.document_id, d.title, c.text, c.page_start, c.page_end, c.char_start FROM chunks c "
        "JOIN documents d ON d.id = c.document_id WHERE c.kind = 'parent' AND d.status = 'ready' "
        "ORDER BY d.created_at, d.title, d.id, c.ordinal"))
    return [Context(r.id, r.document_id, r.title, r.text, r.page_start, r.page_end, r.char_start, 0.0) for r in rows]


async def _to_contexts(session: AsyncSession, ranked: list[Candidate], limit: int) -> list[Context]:
    order: list[UUID] = []
    by_parent: dict[UUID, list[Candidate]] = {}
    for c in ranked:
        if c.parent_id not in by_parent:
            if len(order) >= limit:
                continue
            order.append(c.parent_id)
            by_parent[c.parent_id] = []
        by_parent[c.parent_id].append(c)
    if not order:
        return []
    rows = await session.execute(
        text(
            """
            SELECT c.id, c.document_id, c.text, c.page_start, c.page_end, c.char_start, d.title
            FROM chunks c JOIN documents d ON d.id = c.document_id
            WHERE c.id = ANY(:ids)
            """
        ),
        {"ids": order},
    )
    parents = {r.id: r for r in rows}
    out = []
    for pid in order:
        r = parents[pid]
        matches = by_parent[pid]
        best = matches[0]
        score = best.rerank_score if best.rerank_score is not None else best.fused
        out.append(Context(pid, r.document_id, r.title, r.text, r.page_start, r.page_end, r.char_start,
                           score, matches))
    return out
