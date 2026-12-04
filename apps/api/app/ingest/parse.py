"""Turn an uploaded file into page texts with stable character offsets.

The full document text is the page texts joined by PAGE_SEP. Every chunk, citation and extracted value
stores offsets into that full text, so the UI can highlight the exact source on the right page.
"""

import io
import re
import unicodedata
from dataclasses import dataclass

import pymupdf as fitz

PAGE_SEP = "\n\n"
_SPACES = re.compile(r"[ \t  -​]+")
_MANY_NEWLINES = re.compile(r"\n{3,}")


@dataclass
class Page:
    page_no: int  # 1-based
    char_offset: int  # start of this page in the full text
    text: str


@dataclass
class ParsedDocument:
    pages: list[Page]
    full_text: str


class UnsupportedFile(ValueError):
    pass


def _clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)  # e.g. the "ﬁ" ligature -> "fi", so search and quotes match
    lines = [_SPACES.sub(" ", line).strip() for line in text.replace("\r", "").split("\n")]
    return _MANY_NEWLINES.sub("\n\n", "\n".join(lines)).strip()


def _assemble(page_texts: list[str]) -> ParsedDocument:
    pages, offset, parts = [], 0, []
    for i, raw in enumerate(page_texts, start=1):
        text = _clean(raw)
        pages.append(Page(page_no=i, char_offset=offset, text=text))
        parts.append(text)
        offset += len(text) + len(PAGE_SEP)
    return ParsedDocument(pages=pages, full_text=PAGE_SEP.join(parts))


def parse_pdf(data: bytes) -> ParsedDocument:
    with fitz.open(stream=data, filetype="pdf") as doc:
        return _assemble([page.get_text("text") for page in doc])


def parse_docx(data: bytes) -> ParsedDocument:
    from docx import Document

    doc = Document(io.BytesIO(data))
    return _assemble(["\n".join(p.text for p in doc.paragraphs)])


def parse_file(data: bytes, filename: str) -> tuple[ParsedDocument, str]:
    name = filename.lower()
    if name.endswith(".pdf") or data[:4] == b"%PDF":
        return parse_pdf(data), "application/pdf"
    if name.endswith(".docx"):
        return parse_docx(data), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if name.endswith((".txt", ".md")):
        return _assemble([data.decode("utf-8", errors="replace")]), "text/plain"
    raise UnsupportedFile("Supported files: PDF, DOCX, TXT")


def page_for_offset(pages: list[Page], offset: int) -> int:
    """1-based page number containing a character offset of the full text."""
    current = 1
    for p in pages:
        if p.char_offset <= offset:
            current = p.page_no
        else:
            break
    return current
