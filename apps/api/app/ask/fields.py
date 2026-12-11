"""Extracted fields as sources, so list questions can check every document and not only the few search found.

"Which contracts renew automatically?" has no single passage to find: search returns the five best sections, so
the answer could only ever be partial. But the workspace may already hold a reviewed table with a renewal term,
governing law and so on for every document. Each document's row becomes one compact source; a citation of it
opens the passage the value was taken from.
"""

import re
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ask.highlight import tokens
from app.search.retrieve import Context

KIND = "extracted fields"


@dataclass
class FieldRow:
    label: str
    shown: str
    page: int | None
    quote: str | None
    char_start: int | None
    char_end: int | None


def _show(value, status: str) -> str:
    if value is None or status == "not_found":
        return "not stated"
    shown = ("yes" if value else "no") if isinstance(value, bool) else re.sub(r"\s+", " ", str(value)).strip()
    return f"{shown} (unreviewed)" if status == "needs_review" else shown


async def field_sources(session: AsyncSession) -> tuple[list[Context], list[str]]:
    """One source per document with extracted values (rejected values left out), and the field labels used."""
    rows = list(await session.execute(text(
        "SELECT d.id AS doc, d.title, f.label, v.value, v.status, v.page, v.quote, v.char_start, v.char_end "
        "FROM extracted_values v JOIN documents d ON d.id = v.document_id JOIN field_definitions f ON f.id = v.field_id "
        "WHERE d.status = 'ready' AND v.status <> 'rejected' ORDER BY d.title, d.id, f.position")))
    by_doc: dict = {}
    for r in rows:
        by_doc.setdefault((r.doc, r.title), []).append(
            FieldRow(r.label, _show(r.value, r.status), r.page, r.quote, r.char_start, r.char_end))
    out = []
    for (doc, title), fields in by_doc.items():
        body = "\n".join(f"{f.label}: {f.shown}" for f in fields)
        out.append(Context(doc, doc, title, body, 1, 1, 0, 0.0, fields=fields))
    return out, list(dict.fromkeys(r.label for r in rows))


def _words(s: str) -> set[str]:
    """Words for matching a sentence to a field; 348.00 and 348.0 count as the same number."""
    return {w.rstrip("0").rstrip(".") if w[0].isdigit() and "." in w else w for w in tokens(s)}


def field_place(c: Context, claim: str) -> dict:
    """The field the cited sentence is about (most shared words), shown where its value was found."""
    want = _words(claim) - _words(c.document_title)
    best = max(c.fields, key=lambda f: sum(2 if w[0].isdigit() else 1  # numbers are the most telling; first wins a tie
                                           for w in want & _words(f"{f.label} {f.shown}")))
    if best.char_start is None:  # "not stated": there is no passage, so open the document at its start
        return {"page": 1, "page_end": 1, "quote": "", "char_start": 0, "char_end": 0}
    return {"page": best.page or 1, "page_end": best.page or 1, "quote": best.quote or "",
            "char_start": best.char_start, "char_end": best.char_end}
