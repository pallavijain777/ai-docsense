"""Parent/child chunking.

Children (~250 tokens) are small enough for precise search matches. Each child belongs to a parent
section (~1,500 tokens) that is what the model actually reads, so answers get enough context.
Parents prefer to break at clause or section headings.

Token counts are estimated (~4 characters per token), which is accurate enough for sizing chunks.
"""

import re
from dataclasses import dataclass, field

from app.ingest.parse import ParsedDocument, page_for_offset

CHARS_PER_TOKEN = 4
_HEADING = re.compile(
    r"^\s*(?:ARTICLE\s+[\dIVXLC]+|SECTION\s+\d+|Section\s+\d+|\d{1,2}(?:\.\d{1,2})*\.?\s+[A-Z]|[A-Z][A-Z \-&,]{6,}$)"
)
_SENTENCE = re.compile(r"(?<=[.;:!?])\s+")


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)


@dataclass
class Span:
    start: int
    end: int


@dataclass
class ChildChunk:
    start: int
    end: int
    text: str
    page_start: int
    page_end: int


@dataclass
class ParentChunk:
    start: int
    end: int
    text: str
    page_start: int
    page_end: int
    children: list[ChildChunk] = field(default_factory=list)


def _units(text: str, max_chars: int) -> list[Span]:
    """Split text into line-ish units with offsets; very long lines are split by sentence, then hard."""
    units: list[Span] = []
    for m in re.finditer(r"[^\n]+", text):
        s, e = m.start(), m.end()
        if e - s <= max_chars:
            units.append(Span(s, e))
            continue
        cursor = s
        for piece in _SENTENCE.split(text[s:e]):
            if not piece:
                continue
            ps = text.find(piece, cursor, e)
            ps = cursor if ps < 0 else ps
            pe = ps + len(piece)
            while pe - ps > max_chars:
                units.append(Span(ps, ps + max_chars))
                ps += max_chars
            units.append(Span(ps, pe))
            cursor = pe
    return units


def _group(text: str, units: list[Span], target: int, prefer_heading: bool, overlap_chars: int = 0) -> list[Span]:
    groups: list[Span] = []
    start_idx = 0
    while start_idx < len(units):
        end_idx = start_idx
        size = 0
        while end_idx < len(units):
            u = units[end_idx]
            ulen = u.end - u.start
            if size and size + ulen > target:
                break
            # break early at a heading once the group is reasonably full
            if prefer_heading and size > target * 0.6 and _HEADING.match(text[u.start:u.end]):
                break
            size += ulen + 1
            end_idx += 1
        groups.append(Span(units[start_idx].start, units[end_idx - 1].end))
        if end_idx >= len(units):
            break
        # step back a little for overlap between neighbouring children
        next_idx = end_idx
        if overlap_chars:
            back, k = 0, end_idx - 1
            while k > start_idx and back < overlap_chars:
                back += units[k].end - units[k].start
                k -= 1
            next_idx = max(start_idx + 1, k + 1)
        start_idx = next_idx
    return groups


def chunk_document(doc: ParsedDocument, parent_tokens: int = 1500, child_tokens: int = 250) -> list[ParentChunk]:
    text = doc.full_text
    parent_chars, child_chars = parent_tokens * CHARS_PER_TOKEN, child_tokens * CHARS_PER_TOKEN
    units = _units(text, child_chars)
    parents: list[ParentChunk] = []
    for ps in _group(text, units, parent_chars, prefer_heading=True):
        parent = ParentChunk(
            start=ps.start, end=ps.end, text=text[ps.start:ps.end],
            page_start=page_for_offset(doc.pages, ps.start), page_end=page_for_offset(doc.pages, ps.end - 1),
        )
        inner = [u for u in units if u.start >= ps.start and u.end <= ps.end]
        for cs in _group(text, inner, child_chars, prefer_heading=False, overlap_chars=child_chars // 6):
            parent.children.append(
                ChildChunk(
                    start=cs.start, end=cs.end, text=text[cs.start:cs.end],
                    page_start=page_for_offset(doc.pages, cs.start),
                    page_end=page_for_offset(doc.pages, cs.end - 1),
                )
            )
        parents.append(parent)
    return parents
