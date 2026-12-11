"""List questions ("which contracts…", "how many…"): does the answer name every matching contract, and only those?

The truth comes from CUAD's expert labels for each contract, so no AI judge is needed. A contract counts as named
when its company name appears in the answer. Costs one answer call per question (about $0.002 each).

  python -m app.evals.lists [--label "..."]
"""

import argparse
import asyncio
import json
import re
from uuid import UUID

from sqlalchemy import text

from app.ask.service import answer_once
from app.config import get_settings
from app.db.session import dispose_engine, platform_session, workspace_session
from app.search.scope import _company_key, _norm

# question, CUAD category, test on the label text (None = the clause is present at all)
QUESTIONS = [
    ("Which agreements are governed by New York law?", "Governing Law", "new york"),
    ("Which agreements are governed by Delaware law?", "Governing Law", "delaware"),
    ("How many contracts are governed by California law?", "Governing Law", "california"),
    ("Which contracts renew automatically?", "Renewal Term", None),
    ("Which contracts can a party terminate for convenience?", "Termination For Convenience", None),
    ("Which agreements grant exclusivity?", "Exclusivity", None),
    ("Which contracts cap a party's liability?", "Cap On Liability", None),
    ("Which contracts require a party to carry insurance?", "Insurance", None),  # no extracted field for this
]


async def truth(workspace_id: UUID) -> tuple[dict, dict]:
    raw = get_settings().data_dir / "raw" / "cuad"
    labels = {d["title"]: d for d in json.loads((raw / "CUAD_v1.json").read_text("utf-8"))["data"]}
    by_file = {m["file"]: m["cuad_title"] for m in json.loads((raw / "selected" / "manifest.json").read_text("utf-8"))}
    async with workspace_session(workspace_id) as s:
        docs = {r.title: r.filename for r in await s.execute(text("SELECT title, filename FROM documents"))}
    answers: dict[str, set[str]] = {}
    for q, cat, needle in QUESTIONS:
        hits = set()
        for title, filename in docs.items():
            for para in labels[by_file[filename]]["paragraphs"]:
                for qa in para["qas"]:
                    if qa["id"].split("__", 1)[-1] == cat and not qa.get("is_impossible") and qa["answers"]:
                        label = " ".join(a["text"] for a in qa["answers"]).lower()
                        if needle is None or needle in label:
                            hits.add(title)
        answers[q] = hits
    return answers, docs


def _key(title: str) -> str:  # "Igenebiotechnologyinc" is written "Igene Biotechnology" in answers
    return re.sub(r"(inc|corp|co|ltd|llc|plc|lp|sa)$", "", _company_key(title))


def named(answer: str, titles) -> set[str]:
    flat = _norm(answer)
    return {t for t in titles if len(_key(t)) >= 4 and _key(t) in flat}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="lists")
    a = ap.parse_args()
    async with platform_session() as s:
        ws = (await s.execute(text("SELECT id FROM workspaces WHERE slug = 'contracts'"))).scalar_one()
    expected, docs = await truth(ws)
    tot_hit = tot_exp = tot_named = 0
    cost, rows = 0.0, []
    for q, _, _ in QUESTIONS:
        done = await answer_once(ws, q, scope="admin", save=False)
        got = named(done.get("answer", ""), docs)
        exp = expected[q]
        hit = len(got & exp)
        tot_hit, tot_exp, tot_named = tot_hit + hit, tot_exp + len(exp), tot_named + len(got)
        cost += float(done.get("cost_usd") or 0)
        rows.append({"q": q, "expected": len(exp), "named": len(got), "correct": hit, "answer": done["answer"]})
        print(f"{hit:>2}/{len(exp):<2} found, {len(got) - hit} extra  {q}", flush=True)
    print(json.dumps({"label": a.label, "recall": round(tot_hit / tot_exp, 3),
                      "precision": round(tot_hit / max(tot_named, 1), 3), "cost_usd": round(cost, 4)}))
    out = get_settings().data_dir / "raw" / f"lists_{re.sub(r'[^a-z0-9]+', '_', a.label.lower())}.json"
    out.write_text(json.dumps(rows, indent=1, ensure_ascii=False), "utf-8")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
