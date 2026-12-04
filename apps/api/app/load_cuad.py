"""Load the selected CUAD contracts into the Contracts workspace.

Prerequisite:  python -I data/scripts/fetch_cuad.py
Run:           python -m app.load_cuad
"""

import asyncio
import json
import re
import time

from sqlalchemy import text

from app.config import get_settings
from app.db.session import dispose_engine, platform_session
from app.ingest.pipeline import ingest_document


_KIND = re.compile(r"([A-Za-z][A-Za-z&,'\- ]*?(?:Agreement|Contract|Agreements|License|Licence|Plan))", re.I)
_SUFFIX = re.compile(r"(?<=[a-z])(Inc|Corp|Co|Ltd|Llc|Plc|Lp|Holdings|Group|Technologies|Energy)$")


def pretty_title(cuad_title: str) -> str:
    """'DeltathreeInc_19991102_..._Co-Branding Agreement' -> 'Deltathree Inc – Co-Branding Agreement'."""
    company = cuad_title.split("_", 1)[0].split("-", 1)[0].replace(",", "")
    company = re.sub(r"([a-z])([A-Z])", r"\1 \2", company)  # CamelCase -> words
    if company.isupper():
        company = company.title()
    company = _SUFFIX.sub(r" \1", company).strip()
    tail = cuad_title.rsplit("_", 1)[-1]
    kinds = _KIND.findall(tail) or _KIND.findall(cuad_title)
    kind = re.sub(r"^(EX|Ex)[\- .\d]*", "", kinds[-1]).strip(" -") if kinds else "Agreement"
    kind = kind.split(" - ")[-1].strip()
    kind = kind.title() if kind.isupper() else kind
    return f"{company} – {kind}"


async def retitle() -> None:
    """Re-apply pretty titles to already-loaded contracts."""
    settings = get_settings()
    manifest = json.loads((settings.data_dir / "raw" / "cuad" / "selected" / "manifest.json").read_text("utf-8"))
    async with platform_session() as s:
        ws_id = (await s.execute(text("SELECT id FROM workspaces WHERE slug = 'contracts'"))).scalar_one()
    from app.db.session import workspace_session

    async with workspace_session(ws_id) as s:
        for item in manifest:
            await s.execute(text("UPDATE documents SET title = :t WHERE filename = :f"),
                            {"t": pretty_title(item["cuad_title"]), "f": item["file"]})
    await dispose_engine()


async def main() -> None:
    settings = get_settings()
    sel_dir = settings.data_dir / "raw" / "cuad" / "selected"
    manifest = json.loads((sel_dir / "manifest.json").read_text(encoding="utf-8"))
    async with platform_session() as s:
        ws_id = (await s.execute(text("SELECT id FROM workspaces WHERE slug = 'contracts'"))).scalar_one()

    total_children = 0
    t0 = time.perf_counter()
    for i, item in enumerate(manifest, start=1):
        data = (sel_dir / item["file"]).read_bytes()
        res = await ingest_document(
            ws_id, data, item["file"], title=pretty_title(item["cuad_title"]),
            source=item["source"], licence=item["licence"],
        )
        total_children += res.children
        status = "added" if res.created else "already loaded"
        print(f"[{i:>2}/{len(manifest)}] {status}: {item['file'][:70]} "
              f"({res.pages} pages, {res.parents} sections, {res.children} search chunks)", flush=True)
    print(f"done in {time.perf_counter() - t0:.0f}s, {total_children} new search chunks")
    await dispose_engine()


if __name__ == "__main__":
    import sys

    asyncio.run(retitle() if "--retitle" in sys.argv else main())
