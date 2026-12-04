"""Build the Contracts eval set from CUAD's expert labels (no AI calls, no cost).

Item types
  fact          a question about a named contract whose answer CUAD annotators marked
  unanswerable  a question that presumes a clause the annotators found ABSENT in that contract
                (the right behaviour is to say it isn't in the document, not to invent one)
Every expected answer span is located in OUR parsed text of the contract, so retrieval and citations
can be scored by character overlap, not by guesswork.
"""

import json
import random
from collections import defaultdict
from uuid import UUID

from sqlalchemy import text

from app.config import get_settings
from app.db.session import workspace_session
from app.extract.service import find_quote

SET_NAME = "contracts-cuad"

# CUAD category -> (question template for answerable, template for unanswerable or None)
TEMPLATES: dict[str, tuple[str, str | None]] = {
    "Governing Law": ("Which law governs the {doc}?", None),
    "Parties": ("Who are the parties to the {doc}?", None),
    "Agreement Date": ("What is the date of the {doc}?", None),
    "Expiration Date": ("When does the initial term of the {doc} end?", None),
    "Renewal Term": ("Does the {doc} renew automatically, and for how long?",
                     "How long is each automatic renewal term of the {doc}?"),
    "Notice Period To Terminate Renewal": ("How much notice is required to stop the {doc} from renewing?",
                                           "How much notice is required to stop the {doc} from renewing?"),
    "Cap On Liability": ("What is the cap on liability in the {doc}?", "What is the cap on liability in the {doc}?"),
    "Termination For Convenience": ("Can a party terminate the {doc} for convenience, and how?", None),
    "Exclusivity": ("What exclusivity does the {doc} grant?", None),
    "Non-Compete": ("What non-compete restrictions does the {doc} impose?",
                    "What non-compete restrictions does the {doc} impose?"),
    "Insurance": ("What insurance must a party maintain under the {doc}?",
                  "What insurance must a party maintain under the {doc}?"),
    "Audit Rights": ("What audit rights does the {doc} give?", "What audit rights does the {doc} give?"),
    "Minimum Commitment": ("What minimum purchase or volume commitment does the {doc} require?",
                           "What minimum purchase or volume commitment does the {doc} require?"),
    "Liquidated Damages": (None, "What liquidated damages does the {doc} specify?"),  # type: ignore[dict-item]
}
PER_CATEGORY_FACT = 9
UNANSWERABLE_TOTAL = 40


def _category(qa_id: str) -> str:
    return qa_id.split("__", 1)[1] if "__" in qa_id else qa_id


def _doc_phrase(title: str) -> str:
    company, _, kind = title.partition(" – ")
    return f"{company} {kind}".strip() if kind else title


async def build(workspace_id: UUID, seed: int = 7) -> dict:
    settings = get_settings()
    raw = settings.data_dir / "raw" / "cuad"
    labels = {d["title"]: d for d in json.loads((raw / "CUAD_v1.json").read_text("utf-8"))["data"]}
    manifest = json.loads((raw / "selected" / "manifest.json").read_text("utf-8"))
    by_file = {m["file"]: m["cuad_title"] for m in manifest}

    async with workspace_session(workspace_id) as s:
        docs = list(await s.execute(text("SELECT id, title, filename FROM documents")))
        texts = {}
        for d in docs:
            pages = await s.execute(text("SELECT text FROM document_pages WHERE document_id = :d ORDER BY page_no"),
                                    {"d": d.id})
            texts[d.id] = "\n\n".join(p.text for p in pages)

    rng = random.Random(seed)
    fact: dict[str, list[dict]] = defaultdict(list)
    unanswerable: list[dict] = []
    for d in docs:
        cuad_title = by_file.get(d.filename)
        if not cuad_title or cuad_title not in labels:
            continue
        full = texts[d.id]
        for para in labels[cuad_title]["paragraphs"]:
            for qa in para["qas"]:
                cat = _category(qa["id"])
                if cat not in TEMPLATES:
                    continue
                q_yes, q_no = TEMPLATES[cat]
                phrase = _doc_phrase(d.title)
                if not qa.get("is_impossible") and qa["answers"] and q_yes:
                    spans = []
                    for a in qa["answers"]:
                        loc = find_quote(full, a["text"])
                        if loc:
                            spans.append({"text": a["text"][:1500], "char_start": loc[0], "char_end": loc[1]})
                    if spans:
                        fact[cat].append({"category": "fact", "question": q_yes.format(doc=phrase),
                                          "expected_answer": " | ".join(s["text"][:400] for s in spans[:3]),
                                          "doc": d.id, "spans": spans, "meta": {"cuad_category": cat}})
                elif qa.get("is_impossible") and q_no:
                    unanswerable.append({"category": "unanswerable", "question": q_no.format(doc=phrase),
                                         "expected_answer": "Not stated in this document.", "doc": d.id,
                                         "spans": [], "meta": {"cuad_category": cat}})

    items: list[dict] = []
    for cat, lst in sorted(fact.items()):
        rng.shuffle(lst)
        items += lst[:PER_CATEGORY_FACT]
    rng.shuffle(unanswerable)
    items += unanswerable[:UNANSWERABLE_TOTAL]

    async with workspace_session(workspace_id) as s:
        version = (await s.execute(text("SELECT COALESCE(MAX(version), 0) + 1 FROM eval_sets WHERE name = :n"),
                                   {"n": SET_NAME})).scalar_one()
        set_id = (await s.execute(
            text("INSERT INTO eval_sets (workspace_id, name, version, source) VALUES (:ws, :n, :v, :src) RETURNING id"),
            {"ws": workspace_id, "n": SET_NAME, "v": version, "src": "CUAD v1 expert labels (CC BY 4.0)"})).scalar_one()
        await s.execute(
            text("INSERT INTO eval_items (set_id, workspace_id, category, question, expected_answer, "
                 "expected_document_id, expected_spans, meta) VALUES (:set, :ws, :cat, :q, :a, :doc, "
                 "CAST(:spans AS jsonb), CAST(:meta AS jsonb))"),
            [{"set": set_id, "ws": workspace_id, "cat": i["category"], "q": i["question"], "a": i["expected_answer"],
              "doc": i["doc"], "spans": json.dumps(i["spans"]), "meta": json.dumps(i["meta"])} for i in items],
        )
    counts = defaultdict(int)
    for i in items:
        counts[i["category"]] += 1
    return {"set_id": set_id, "version": version, "items": len(items), **counts,
            "categories": sorted({i["meta"]["cuad_category"] for i in items})}
