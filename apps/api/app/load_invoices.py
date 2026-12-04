"""Load the synthetic invoices into the Invoices workspace.

Prerequisite:  python ../../data/scripts/make_invoices.py
Run:           python -m app.load_invoices
"""

import asyncio
import json

from sqlalchemy import text

from app.config import get_settings
from app.db.session import dispose_engine, platform_session
from app.ingest.pipeline import ingest_document

LICENCE = "Synthetic sample (fictional companies)"


async def main() -> None:
    folder = get_settings().data_dir / "samples" / "invoices"
    truth = json.loads((folder / "ground_truth.json").read_text("utf-8"))
    async with platform_session() as s:
        ws = (await s.execute(text("SELECT id FROM workspaces WHERE slug = 'invoices'"))).scalar_one()
    for t in truth:
        title = f"{t['supplier_name']} – {t['invoice_number']}" + (" (re-sent)" if "duplicate_of_03" in t["issues"] else "")
        res = await ingest_document(ws, (folder / t["file"]).read_bytes(), t["file"], title=title,
                                    source="AI DocSense synthetic invoice generator", licence=LICENCE)
        print(f"{'added' if res.created else 'exists'}: {title}")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
