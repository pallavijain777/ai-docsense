"""Load the synthetic tenders into the Tenders workspace.

Prerequisite:  python ../../data/scripts/make_tenders.py
Run:           python -m app.load_tenders
"""

import asyncio
import json

from sqlalchemy import text

from app.config import get_settings
from app.db.session import dispose_engine, platform_session, workspace_session
from app.ingest.pipeline import ingest_document


async def main() -> None:
    folder = get_settings().data_dir / "samples" / "tenders"
    truth = json.loads((folder / "ground_truth.json").read_text("utf-8"))
    async with platform_session() as s:
        ws = (await s.execute(text("SELECT id FROM workspaces WHERE slug = 'tenders'"))).scalar_one()
    for t in truth:
        res = await ingest_document(ws, (folder / t["file"]).read_bytes(), t["file"],
                                    title=f"{t['buyer']} – {t['title']}",
                                    source="AI DocSense synthetic tender generator",
                                    licence="Synthetic sample (fictional buyer)")
        print(f"{'added' if res.created else 'exists'}: {t['buyer']} – {t['title']}")
    async with workspace_session(ws) as s:
        flags = (await s.execute(text("SELECT count(*) FROM security_flags"))).scalar_one()
    print(f"security flags raised at ingestion: {flags}")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
