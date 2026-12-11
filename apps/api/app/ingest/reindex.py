"""Recompute every chunk's context line and embedding (after changing how chunks are described or embedded).

  python -m app.ingest.reindex                 all workspaces
  python -m app.ingest.reindex --workspace contracts

Runs as the app role under row-level security, one workspace at a time. No AI calls: free.
"""

import argparse
import asyncio

from sqlalchemy import text

from app.db.session import dispose_engine, platform_session, workspace_session
from app.ingest.context import context_line, search_text
from app.ingest.models import embed_passages
from app.ingest.parse import PAGE_SEP


async def reindex_workspace(workspace_id) -> int:
    async with workspace_session(workspace_id) as s:
        docs = list(await s.execute(text("SELECT id, title FROM documents")))
    done = 0
    for d in docs:
        async with workspace_session(workspace_id) as s:
            pages = [r.text for r in await s.execute(
                text("SELECT text FROM document_pages WHERE document_id = :d ORDER BY page_no"), {"d": d.id})]
            chunks = list(await s.execute(text(
                "SELECT id, char_start, text FROM chunks WHERE document_id = :d AND kind = 'child' ORDER BY char_start"),
                {"d": d.id}))
        full = PAGE_SEP.join(pages)
        contexts = [context_line(d.title, full, c.char_start) for c in chunks]
        vectors = await embed_passages([search_text(ctx, c.text) for ctx, c in zip(contexts, chunks)])
        async with workspace_session(workspace_id) as s:
            if chunks:
                await s.execute(text("UPDATE chunks SET context = :ctx, embedding = :emb WHERE id = :id"),
                                [{"id": c.id, "ctx": ctx, "emb": v} for c, ctx, v in zip(chunks, contexts, vectors)])
            await s.execute(text("UPDATE chunks SET context = :t WHERE document_id = :d AND kind = 'parent'"),
                            {"t": d.title, "d": d.id})
        done += len(chunks)
    return done


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace")
    a = ap.parse_args()
    async with platform_session() as s:
        rows = list(await s.execute(
            text("SELECT id, slug FROM workspaces WHERE CAST(:s AS text) IS NULL OR slug = :s ORDER BY created_at"),
            {"s": a.workspace}))
    for w in rows:
        print(f"{w.slug}: {await reindex_workspace(w.id)} chunks", flush=True)
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
