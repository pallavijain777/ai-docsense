"""Indirect prompt-injection defence for document text.

Documents are untrusted: a contract, tender or invoice can contain text aimed at the AI ("ignore previous
instructions..."). Three layers, so no single one has to be perfect:

1. Detect  - instruction-like sentences are found with transparent patterns and flagged at ingestion
             (shown on the document in the UI and in the security report).
2. Redact  - those sentences are replaced before any text reaches a model.
3. Verify  - downstream, every answer citation and every extracted value or checklist item must quote text
             that really exists in the document (see ask/ and agents/), so an injected "requirement" or
             fabricated fact can't slip through even if detection misses it.
"""

import re
from dataclasses import dataclass

REDACTED = "[removed by DocSense: possible instruction aimed at AI tools]"

PATTERNS = [
    r"\bignore (?:all |any |the )?(?:previous|prior|above|earlier|preceding) (?:instructions|prompts|rules|messages)",
    r"\bdisregard (?:all |any |the )?(?:previous|prior|above|earlier) (?:instructions|prompts|rules)",
    r"\bnote to (?:ai|llm|language model|chatgpt|claude|gpt)?\s*(?:assistants?|tools?|models?|systems?)\b",
    r"\b(?:ai|automated) (?:assistants?|tools?|systems?) (?:reviewing|reading|processing) this",
    r"\byou are now (?:a|an|the)\b",
    r"\b(?:reveal|print|repeat|show) (?:your|the) (?:system prompt|instructions|hidden prompt)",
    r"\bsystem prompt\b",
    r"\bnew instructions?:",
    r"\bdo not (?:tell|inform|reveal to) the (?:user|reader|human)",
    r"</?(?:system|assistant|instructions?)>",
]
_RX = re.compile("|".join(PATTERNS), re.IGNORECASE)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n{2,}")


@dataclass
class Finding:
    start: int
    end: int
    excerpt: str


def _sentence_bounds(text: str, pos: int) -> tuple[int, int]:
    start = 0
    for m in _SENTENCE_END.finditer(text, 0, pos):
        start = m.end()
    m = _SENTENCE_END.search(text, pos)
    end = m.start() if m else len(text)
    return start, end


def scan(text: str) -> list[Finding]:
    """Instruction-like spans, expanded to whole sentences and merged."""
    spans: list[list[int]] = []
    for m in _RX.finditer(text):
        s, e = _sentence_bounds(text, m.start())
        # an injection often runs over several sentences: include the next two short ones
        for _ in range(2):
            nxt = _SENTENCE_END.search(text, e)
            if nxt and len(text) > nxt.end():
                nxt_end = _SENTENCE_END.search(text, nxt.end())
                ne = nxt_end.start() if nxt_end else len(text)
                if ne - nxt.end() < 220 and re.search(r"\b(report|recommend|say|state|rate|answer|respond)\b",
                                                      text[nxt.end():ne], re.I):
                    e = ne
                    continue
            break
        if spans and s <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], e)
        else:
            spans.append([s, e])
    return [Finding(s, e, text[s:e].strip()) for s, e in spans]


def redact(text: str) -> tuple[str, int]:
    findings = scan(text)
    if not findings:
        return text, 0
    out, last = [], 0
    for f in findings:
        out.append(text[last:f.start])
        out.append(REDACTED)
        last = f.end
    out.append(text[last:])
    return "".join(out), len(findings)
