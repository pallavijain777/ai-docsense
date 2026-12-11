"""Citations highlight the passage behind each cited sentence, and list answers never claim a false total."""

from types import SimpleNamespace
from uuid import uuid4

from app.ask.highlight import Span, cited_claims, locate
from app.ask.service import LIST_CAVEAT, LIST_OPENING, _citations, _coverage

PAGE_1 = """Riverside Borough Council - Invitation to Tender
Issued: 3 November 2026
Deadline for submissions: 18 December 2026 at 12:00 (UK time)
M3 MUST Security The supplier must hold a current Cyber Essentials Plus certificate.
M5 MUST Insurance The supplier must hold professional indemnity insurance of at least £5 million.
"""
PAGE_2 = """Either party may end this agreement for convenience by giving the other at least sixty (60)
days' written notice. Notices must be sent by post.
This agreement is governed by the laws of England.
"""
SECTION = PAGE_1 + PAGE_2
PAGES = [Span(0, len(PAGE_1)), Span(len(PAGE_1), len(SECTION))]


def found(claim: str, question: str = "") -> str | None:
    hit = locate(SECTION, PAGES, claim, question)
    return SECTION[hit.start:hit.end] if hit else None


def test_each_marker_gets_the_text_it_supports():
    answer = "It closes on 18 December [S1]. It needs £5m cover [S1][S2].\n- Security: Cyber Essentials Plus. [S1]"
    claims = cited_claims(answer)
    assert [n for n, _ in claims] == [1, 1, 2, 1]
    assert "18 December" in claims[0][1] and "£5m" in claims[1][1]
    assert claims[1][1] == claims[2][1]  # [S1][S2] share a sentence
    assert "cover" not in claims[3][1]  # a new line starts a new claim


def test_highlight_is_the_fact_not_the_top_of_the_section():
    hit = found("Submissions are due by 18 December 2026 at 12:00")
    assert hit == "Deadline for submissions: 18 December 2026 at 12:00 (UK time)"
    assert found("It requires professional indemnity insurance of at least £5m").startswith("M5 MUST Insurance")


def test_highlight_covers_the_whole_wrapped_sentence():
    hit = found("Either side can terminate for convenience on 60 days' notice")
    assert hit.startswith("Either party may end") and "written notice." in hit


def test_no_highlight_when_nothing_fits():
    assert found("The chief executive earns a large annual salary") is None


def test_same_source_cited_twice_has_two_places():
    doc = uuid4()
    match = SimpleNamespace(page_start=1, page_end=1, text="top of the section", char_start=100, char_end=118)
    ctx = SimpleNamespace(document_id=doc, document_title="Riverside", text=SECTION, char_start=100, score=1.0, fields=None,
                          matches=[match])
    pages = {doc: [SimpleNamespace(page_no=1, char_offset=100, size=len(PAGE_1)),
                   SimpleNamespace(page_no=2, char_offset=100 + len(PAGE_1), size=len(PAGE_2))]}
    answer = "Cyber Essentials Plus is required [S1]. English law: governed by the laws of England [S1]. See [S7]."
    text, cites = _citations(answer, [ctx], pages, "What is required?")
    assert "[S7]" not in text and len(cites) == 1
    first, second = cites[0]["places"]
    assert first["page"] == 1 and "Cyber Essentials Plus" in first["quote"]
    assert second["page"] == 2 and "laws of England" in second["quote"]
    assert cites[0]["quote"] == first["quote"]
    assert SECTION[second["char_start"] - 100:second["char_end"] - 100] == second["quote"]


def test_model_is_told_when_it_sees_only_some_documents():
    seen = [SimpleNamespace(document_id=i, matches=[1]) for i in (1, 1, 2)]
    partial = _coverage(seen, 39)
    assert "from 2 documents. 37 more" in partial and LIST_OPENING in partial and LIST_CAVEAT in partial
    assert LIST_OPENING not in _coverage(seen, 2)
    with_fields = _coverage(seen, 39, fields=[object()] * 39, labels=["Governing law", "Renewal term"])
    assert "covering all 39 documents" in with_fields and "Governing law, Renewal term" in with_fields
    assert "check every one of those sources" in with_fields and LIST_OPENING in with_fields  # form kept for other topics
