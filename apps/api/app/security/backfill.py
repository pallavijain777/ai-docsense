"""Scan already-loaded documents for prompt injection and record flags:  python -m app.security.backfill"""

import asyncio

from sqlalchemy import text

from app.db.session import dispose_engine, platform_session, workspace_session
from app.ingest.parse import Page, page_for_offset
from app.security.injection import scan


async def main() -> None:
    async with platform_session() as s:
        workspaces = list(await s.execute(text("SELECT id, slug FROM workspaces WHERE is_public_demo")))
    for ws in workspaces:
        found = 0
        async with workspace_session(ws.id) as s:
            docs = list(await s.execute(text("SELECT id, title FROM documents")))
            for d in docs:
                pages = [Page(r.page_no, r.char_offset, r.text) for r in await s.execute(
                    text("SELECT page_no, char_offset, text FROM document_pages WHERE document_id = :d ORDER BY page_no"),
                    {"d": d.id})]
                full = "\n\n".join(p.text for p in pages)
                await s.execute(text("DELETE FROM security_flags WHERE document_id = :d"), {"d": d.id})
                for f in scan(full):
                    found += 1
                    print(f"  [{ws.slug}] {d.title}: {f.excerpt[:120]}")
                    await s.execute(text(
                        "INSERT INTO security_flags (workspace_id, document_id, kind, excerpt, page, char_start, char_end) "
                        "VALUES (:ws, :doc, 'prompt_injection', :ex, :p, :cs, :ce)"),
                        {"ws": ws.id, "doc": d.id, "ex": f.excerpt[:1000], "p": page_for_offset(pages, f.start),
                         "cs": f.start, "ce": f.end})
        print(f"{ws.slug}: {len(docs)} documents scanned, {found} flagged")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
