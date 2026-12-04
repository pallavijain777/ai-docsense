"""Document scoping: when a question names a specific document, search only inside it.

Measured on the CUAD eval set: questions like "What is the cap on liability in the Pareteum hosting agreement?"
otherwise pull in look-alike clauses from other contracts. Matching is deliberately simple and transparent:
the company part of each title, compared without spaces or punctuation, then the document kind
("hosting agreement") to break ties between documents from the same company.
"""

import re
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_NON_ALNUM = re.compile(r"[^a-z0-9]")
_GENERIC = {"inc", "corp", "co", "ltd", "llc", "plc", "lp", "group", "holdings", "the", "company"}


def _norm(s: str) -> str:
    return _NON_ALNUM.sub("", s.lower())


def _company_key(title: str) -> str:
    company = title.split(" – ", 1)[0]
    words = [w for w in re.findall(r"[A-Za-z0-9]+", company) if w.lower() not in _GENERIC]
    return _norm("".join(words))


async def scope_documents(session: AsyncSession, question: str) -> list[UUID] | None:
    """Documents the question explicitly refers to, or None to search the whole workspace."""
    q = _norm(question)
    q_words = set(re.findall(r"[a-z]+", question.lower()))
    rows = list(await session.execute(text("SELECT id, title FROM documents WHERE status = 'ready'")))
    matches = []
    for r in rows:
        key = _company_key(r.title)
        if len(key) >= 4 and key in q:
            kind_words = set(re.findall(r"[a-z]+", r.title.split(" – ", 1)[-1].lower())) - {"agreement"}
            matches.append((len(kind_words & q_words), len(key), r.id))
    if not matches:
        return None
    best_kind = max(m[0] for m in matches)
    chosen = [m for m in matches if m[0] == best_kind]
    longest = max(m[1] for m in chosen)  # prefer the most specific company name
    return [m[2] for m in chosen if m[1] == longest]
