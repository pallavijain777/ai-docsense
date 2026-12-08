"""Find the passage that supports each cited sentence, so a citation highlights the fact and not just the section.

Search matches passages to the question. The sentence being cited may rest on another part of the same section,
and one source is often cited for several facts. So for every [S#] in the answer, score short runs of lines in that
source against the words of the cited sentence (rare words and numbers count most). Plain text matching: no AI call.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass

CITE = re.compile(r"\[S(\d{1,2})\]")
_GROUP = re.compile(r"(?:\[S\d{1,2}\][\s,;]*)+")
_TOKEN = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+")
_SENTENCE_END = re.compile(r"[.;:!?][\"'”’)\]]*\s+")
MAX_CHARS = 450  # longest run of lines scored
MAX_EXTEND = 250  # how far to grow either way to reach the edge of the sentence
MIN_COVERAGE = 0.3  # below this share of the sentence's weight, keep the search match instead
QUESTION_WEIGHT = 0.3  # the question only breaks ties
LENGTH_PENALTY = 0.3  # longer runs must earn their length, so the highlight stays tight
_CODE = re.compile(r"\b[A-Z]{2,}[A-Z0-9]*(?:[-/][A-Z0-9]+)*[-/][A-Z0-9]*\d[A-Z0-9]*\b")  # RBC-2026-IT-114, NWA/DMS/2026/07
_QUOTED = re.compile(r"[\"“]([^\"”]{4,})[\"”]")
_STOP = set("a an and any are as at be been but by can do does each either for from has have if in into is it its may "
            "no not of on or other s shall so such than that the their them then there these they this those to under "
            "was were what when which who will with would source sources document documents says states".split())
_NUMBERS = {w: str(n) for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split())}
_NUMBERS |= {"twenty": "20", "thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "ninety": "90"}


@dataclass
class Span:
    start: int
    end: int


def tokens(text: str) -> list[str]:
    out = []
    for t in _TOKEN.findall(text.lower()):
        if t[0].isdigit():
            out.append(t.replace(",", "").lstrip("0") or "0")
        elif t in _NUMBERS:
            out.append(_NUMBERS[t])
        elif t == "m":  # £5m
            out.append("millio")
        elif t not in _STOP and len(t) > 1:
            out.append(t.rstrip("s")[:6])  # crude stem: terminate, termination, terminating
    return out


def cited_claims(answer: str) -> list[tuple[int, str]]:
    """(source number, the text it supports) for every [S#], in order. [S1][S2] share the same text."""
    out: list[tuple[int, str]] = []
    prev_end, last = 0, ""
    for g in _GROUP.finditer(answer):
        line_start = answer.rfind("\n", 0, g.start()) + 1
        claim = answer[max(prev_end, line_start):g.start()]
        if not tokens(claim):  # a marker alone on its line, or straight after another
            claim = last
        out += [(int(n), claim) for n in CITE.findall(g.group())]
        prev_end, last = g.end(), claim
    return out


def _lines(text: str, pages: list[Span]) -> list[tuple[int, Span]]:
    """Lines (long ones split into sentences) with the index of the page each is on."""
    out = []
    for p, page in enumerate(pages):
        for m in re.finditer(r"[^\n]+", text[page.start:page.end]):
            start, end = page.start + m.start(), page.start + m.end()
            while end - start > MAX_CHARS:
                cut = [e.end() for e in _SENTENCE_END.finditer(text, start, start + MAX_CHARS)]
                stop = cut[-1] if cut else start + MAX_CHARS
                out.append((p, Span(start, stop)))
                start = stop
            if text[start:end].strip():
                out.append((p, Span(start, end)))
    return out


def _whole_sentence(text: str, span: Span, page: Span) -> Span:
    """Grow the span to the edges of its sentence. Short lines (tables, headings, addresses) are left as they are."""
    def wraps(line_end: int) -> bool:  # does the sentence run over the line break at line_end?
        line = text[max(page.start, text.rfind("\n", 0, line_end) + 1):line_end].strip()
        if len(line) < 60 or re.search(r"[.;:!?][\"'”’)\]]*$", line):
            return False
        return len(line) >= 75 or text[line_end + 1:line_end + 2].islower()

    start, end = span.start, span.end
    while start - 1 > page.start and span.start - start < MAX_EXTEND and text[start - 1] == "\n" and wraps(start - 1):
        prev = max(text.rfind("\n", page.start, start - 1) + 1, page.start)
        ends = [m.end() for m in _SENTENCE_END.finditer(text, prev, start)]
        start = ends[-1] if ends else prev
        if ends:
            break
    while end < page.end and end - span.end < MAX_EXTEND and text[end] == "\n" and wraps(end):
        nxt = text.find("\n", end + 1, page.end)
        nxt = page.end if nxt < 0 else nxt
        stop = re.compile(r"[.;!?][\"'”’)\]]*(?=\s|$)").search(text, end + 1, nxt)
        end = stop.end() if stop else nxt
        if stop:
            break
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return Span(start, end)


def locate(section: str, pages: list[Span], claim: str, question: str = "", title: str = "") -> Span | None:
    """The part of `section` that best supports `claim`, kept within one page. None if nothing fits well."""
    # the document's own name and reference say which document it is, not where the fact is
    named = set(tokens(title))
    facts = [w for w in tokens(_CODE.sub(" ", claim)) if w not in named] or tokens(claim)
    quoted = {w for q in _QUOTED.findall(claim) for w in tokens(q)}
    lines = _lines(section, pages)
    words = [set(tokens(section[ln.start:ln.end])) for _, ln in lines]
    df = Counter(w for ws in words for w in ws)

    def weight(w: str) -> float:
        return math.log(1 + len(lines) / df[w]) * (1.5 if w[0].isdigit() else 1.0) if w in df else 0.0

    wanted = {w: weight(w) * (2 if w in quoted else 1) for w in set(facts)}
    total = sum(v or math.log(1 + len(lines)) for v in wanted.values())
    if not total:
        return None
    hints = {w: weight(w) * QUESTION_WEIGHT for w in set(tokens(question)) - set(wanted) - named}
    best, best_score, best_found = None, 0.0, 0.0
    for i, (page, first) in enumerate(lines):
        seen: set[str] = set()
        for j in range(i, len(lines)):
            p, ln = lines[j]
            size = ln.end - first.start
            if p != page or (j > i and size > MAX_CHARS):
                break
            seen |= words[j]
            found = sum(v for w, v in wanted.items() if w in seen)
            score = found + sum(v for w, v in hints.items() if w in seen) - LENGTH_PENALTY * total * size / MAX_CHARS
            if score > best_score:
                best, best_score, best_found = (page, Span(first.start, ln.end)), score, found
    if best is None or best_found < MIN_COVERAGE * total:
        return None
    return _whole_sentence(section, best[1], pages[best[0]])
