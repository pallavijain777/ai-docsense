"""Quick manual check of retrieval:  python -m app.search.try_search "your question" [mode]"""

import asyncio
import sys

from sqlalchemy import text

from app.db.session import dispose_engine, platform_session, workspace_session
from app.search.retrieve import retrieve


async def main(question: str, mode: str) -> None:
    async with platform_session() as s:
        ws = (await s.execute(text("SELECT id FROM workspaces WHERE slug = 'contracts'"))).scalar_one()
    async with workspace_session(ws) as s:
        res = await retrieve(s, question, mode=mode)  # type: ignore[arg-type]
    print(f"timings {res.timings_ms}  top_score {res.top_score}")
    for c in res.contexts:
        snippet = c.matches[0].text[:160].replace("\n", " ")
        print(f"- {c.score:6.2f}  {c.document_title[:45]:45} p.{c.page_start}  | {snippet}")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "hybrid_rerank"))
