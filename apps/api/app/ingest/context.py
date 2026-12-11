"""Context for search chunks: what each chunk is part of.

A chunk such as "The term shall be three years" doesn't say which agreement or section it comes from, so a
question naming either can miss it. Each chunk gets one line, "<document title> · <section heading>", that is
embedded with it and included in keyword search (the "contextual retrieval" idea, without an AI call: the title
and the nearest heading above the chunk are already in the document).
"""

import re

from app.ingest.chunk import _HEADING

MAX_LOOKBACK = 6000  # a heading further up than this probably no longer describes the chunk
MAX_HEADING = 70
_TITLE = re.compile(r"^(\S+ [^.;:]{2,60}?)[.;:](?:\s|$)")


def heading_before(full_text: str, offset: int) -> str | None:
    """The nearest heading line at or above `offset` (the chunk's own first line counts)."""
    line_end = full_text.find("\n", offset)
    window_end = len(full_text) if line_end < 0 else line_end
    floor = max(0, offset - MAX_LOOKBACK)
    for m in reversed(list(re.finditer(r"[^\n]+", full_text[floor:window_end]))):
        line = re.sub(r"\s+", " ", m.group().strip())
        if not _HEADING.match(line):
            continue
        # "2. Payment Terms. Upon signing…" -> "2. Payment Terms"; a numbered clause with no short title is not one
        title = _TITLE.match(line)
        heading = title.group(1) if title else line if len(line) <= MAX_HEADING else None
        if heading and len(re.findall(r"[A-Za-z]", heading)) >= 4:
            return heading
    return None


def context_line(title: str, full_text: str, start: int) -> str:
    heading = heading_before(full_text, start)
    return f"{title} · {heading}" if heading and heading.lower() not in title.lower() else title


def search_text(context: str | None, text: str) -> str:
    """What gets embedded and reranked: the context line, then the chunk."""
    return f"{context}\n{text}" if context else text
