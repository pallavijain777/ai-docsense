"""Eval runners.

retrieval  (free)  For every answerable item: does a top-5 retrieved section overlap the labelled answer?
                   Run for each search mode to get the before/after numbers.
answers    (costs) Full pipeline per item, then an LLM judge scores correctness and faithfulness.
                   Uses the 'admin' budget scope, so it can't eat the public demo's daily cap.
extraction (costs) Extract fields from N contracts and compare with CUAD labels by text overlap.
"""

import json
import statistics
import time
from uuid import UUID

from sqlalchemy import text

from app.ask.service import answer_once
from app.db.session import workspace_session
from app.extract.service import extract_document
from app.gateway import CallContext, generate
from app.search.retrieve import retrieve


async def latest_set(workspace_id: UUID) -> UUID:
    async with workspace_session(workspace_id) as s:
        return (await s.execute(text("SELECT id FROM eval_sets ORDER BY version DESC LIMIT 1"))).scalar_one()


async def _items(workspace_id: UUID, set_id: UUID, categories: tuple[str, ...]) -> list:
    async with workspace_session(workspace_id) as s:
        return list(await s.execute(
            text("SELECT id, category, question, expected_answer, expected_document_id, expected_spans, meta "
                 "FROM eval_items WHERE set_id = :s AND category = ANY(:c) ORDER BY id"),
            {"s": set_id, "c": list(categories)}))


def _overlaps(doc_id, start: int, end: int, item) -> bool:
    if str(doc_id) != str(item.expected_document_id):
        return False
    return any(sp["char_start"] < end and start < sp["char_end"] for sp in item.expected_spans)


async def _save_run(workspace_id: UUID, set_id: UUID, label: str, config: dict, metrics: dict, cost: float,
                    results: list[dict]) -> UUID:
    async with workspace_session(workspace_id) as s:
        run_id = (await s.execute(
            text("INSERT INTO eval_runs (set_id, workspace_id, label, config, metrics, cost_usd) "
                 "VALUES (:s, :ws, :l, CAST(:c AS jsonb), CAST(:m AS jsonb), :cost) RETURNING id"),
            {"s": set_id, "ws": workspace_id, "l": label, "c": json.dumps(config), "m": json.dumps(metrics),
             "cost": cost})).scalar_one()
        if results:
            await s.execute(
                text("INSERT INTO eval_results (run_id, item_id, workspace_id, answer, retrieved, scores) "
                     "VALUES (:r, :i, :ws, :a, CAST(:ret AS jsonb), CAST(:sc AS jsonb))"),
                [{"r": run_id, "i": r["item_id"], "ws": workspace_id, "a": r.get("answer"),
                  "ret": json.dumps(r.get("retrieved", []), default=str), "sc": json.dumps(r.get("scores", {}))}
                 for r in results])
    return run_id


# ------------------------------------------------------------------ retrieval (free)
async def run_retrieval(workspace_id: UUID, mode: str, label: str | None = None, scope: bool = True) -> dict:
    set_id = await latest_set(workspace_id)
    items = await _items(workspace_id, set_id, ("fact",))
    hits, mrr, results, times = 0, 0.0, [], []
    for it in items:
        t = time.perf_counter()
        async with workspace_session(workspace_id) as s:
            res = await retrieve(s, it.question, mode=mode, scope=scope)  # type: ignore[arg-type]
        times.append((time.perf_counter() - t) * 1000)
        rank = next((i for i, c in enumerate(res.contexts, start=1)
                     if _overlaps(c.document_id, c.char_start, c.char_start + len(c.text), it)), None)
        hits += rank is not None
        mrr += 1 / rank if rank else 0
        results.append({"item_id": it.id, "scores": {"hit": rank is not None, "rank": rank},
                        "retrieved": [{"doc": str(c.document_id), "page": c.page_start} for c in res.contexts]})
    n = len(items) or 1
    metrics = {"retrieval_hit_rate": hits / n, "retrieval_mrr": mrr / n, "items": len(items),
               "p95_search_ms": sorted(times)[int(0.95 * (len(times) - 1))] if times else 0}
    await _save_run(workspace_id, set_id, label or f"Search: {mode}",
                    {"kind": "retrieval", "mode": mode, "scope": scope}, metrics, 0.0, results)
    return metrics


# ------------------------------------------------------------------ answers (judge)
JUDGE_SYSTEM = """You grade answers from a document Q&A system against a reference.

Return:
- correctness: "correct" (matches the reference in substance), "partial" (some key facts right, some missing
  or wrong), "incorrect" (wrong or invented facts), or "refused" (said it could not find the answer).
  For questions where the reference says the document does not state it, an answer that says so (or refuses)
  is "correct", and any answer that supplies a value is "incorrect".
- faithful: true only if every factual claim in the answer is supported by the cited source text provided.
  A refusal is faithful.
- reason: one sentence."""

JUDGE_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["correctness", "faithful", "reason"],
    "properties": {"correctness": {"type": "string", "enum": ["correct", "partial", "incorrect", "refused"]},
                   "faithful": {"type": "boolean"}, "reason": {"type": "string"}},
}


async def _judge(workspace_id: UUID, it, done: dict, judge_tier: str) -> dict:
    # The full sections the answer cites, not only the highlighted passages: section numbers, dates and other details
    # from the same section are supported too.
    sections = [r.get("parent_id") for r in done.get("retrieved", [])]
    async with workspace_session(workspace_id) as s:
        full = {str(r.id): r.text for r in await s.execute(
            text("SELECT id, text FROM chunks WHERE CAST(id AS text) = ANY(:ids)"), {"ids": [x for x in sections if x]})}
    parts = []
    for c in done.get("citations", []):
        section = full.get(str(sections[c["n"] - 1])) if c["n"] <= len(sections) else None
        body = section or "\n".join(p["quote"] for p in c.get("places") or [c])
        parts.append(f"[S{c['n']}] {c['document_title']} p.{c['page']}: {body}")
    cites = "\n\n".join(parts)
    user = (f"Question: {it.question}\n\nReference answer: {it.expected_answer}\n\n"
            f"System answer: {done.get('answer', '')}\n\nCited source text:\n{cites or '(none)'}")
    res = await generate(CallContext(purpose="judge", workspace_id=workspace_id, scope="admin"), tier=judge_tier,  # type: ignore[arg-type]
                         system=JUDGE_SYSTEM, user=user, max_tokens=600, json_schema=JUDGE_SCHEMA, effort="low")
    return json.loads(res.text) | {"judge_cost": res.cost_usd}


async def run_answers(workspace_id: UUID, label: str, limit: int | None = None, judge_tier: str = "strong",
                      provider: str | None = None) -> dict:
    set_id = await latest_set(workspace_id)
    items = await _items(workspace_id, set_id, ("fact", "unanswerable"))
    if limit:
        items = items[:limit]
    results, cost, latencies = [], 0.0, []
    for i, it in enumerate(items, start=1):
        done = await answer_once(workspace_id, it.question, provider=provider, scope="admin", save=False)
        verdict = await _judge(workspace_id, it, done, judge_tier)
        cost += float(done.get("cost_usd") or 0) + verdict.pop("judge_cost")
        latencies.append(done.get("timings", {}).get("total", 0))
        cited_ok = [any(str(c["document_id"]) == str(it.expected_document_id) for c in done.get("citations", []))]
        cite_prec = (sum(str(c["document_id"]) == str(it.expected_document_id) for c in done.get("citations", []))
                     / len(done["citations"])) if done.get("citations") else None
        results.append({"item_id": it.id, "answer": done.get("answer"), "retrieved": done.get("retrieved", []),
                        "scores": verdict | {"status": done.get("status"), "category": it.category,
                                             "citation_precision": cite_prec, "cited_expected_doc": cited_ok[0],
                                             "cost_usd": done.get("cost_usd"),
                                             "latency_ms": done.get("timings", {}).get("total")}})
        print(f"[{i}/{len(items)}] {it.category:12} {verdict['correctness']:9} {it.question[:70]}", flush=True)

    fact = [r["scores"] for r in results if r["scores"]["category"] == "fact"]
    unans = [r["scores"] for r in results if r["scores"]["category"] == "unanswerable"]
    answered = [r for r in results if r["scores"]["status"] == "answered"]
    precs = [r["scores"]["citation_precision"] for r in answered if r["scores"]["citation_precision"] is not None]
    metrics = {
        "correctness": (sum(s["correctness"] == "correct" for s in fact) + 0.5 * sum(s["correctness"] == "partial"
                        for s in fact)) / len(fact) if fact else None,
        "faithfulness": sum(r["scores"]["faithful"] for r in answered) / len(answered) if answered else None,
        "citation_precision": statistics.mean(precs) if precs else None,
        "refusal_accuracy": sum(s["correctness"] in ("correct", "refused") for s in unans) / len(unans) if unans else None,
        "false_refusal_rate": sum(s["status"] == "not_found" for s in fact) / len(fact) if fact else None,
        "cost_per_answer_usd": statistics.mean([float(r["scores"]["cost_usd"] or 0) for r in results]) if results else 0,
        "p95_latency_ms": sorted(latencies)[int(0.95 * (len(latencies) - 1))] if latencies else 0,
        "items": len(results),
    }
    await _save_run(workspace_id, set_id, label, {"kind": "answers", "judge_tier": judge_tier, "provider": provider},
                    metrics, cost, results)
    return metrics | {"run_cost_usd": round(cost, 4)}


# ------------------------------------------------------------------ invoice extraction vs exact ground truth
async def run_invoice_extraction(workspace_id: UUID, label: str, docs: int = 24) -> dict:
    """Synthetic invoices have exact answers, so every field is scored by normalised equality."""
    from app.config import get_settings
    from app.extract.service import normalise

    truth = {t["file"]: t for t in json.loads(
        (get_settings().data_dir / "samples" / "invoices" / "ground_truth.json").read_text("utf-8"))}
    async with workspace_session(workspace_id) as s:
        documents = list(await s.execute(text("SELECT id, filename FROM documents ORDER BY filename LIMIT :n"),
                                         {"n": docs}))
        ftypes = {r.key: r.type for r in await s.execute(text("SELECT key, type FROM field_definitions"))}
    per_field: dict[str, list[bool]] = {}
    cost = 0.0
    for d in documents:
        cost += (await extract_document(workspace_id, d.id, scope="admin"))["cost_usd"]
        async with workspace_session(workspace_id) as s:
            got = {r.key: r for r in await s.execute(text(
                "SELECT f.key, v.value, v.status FROM extracted_values v JOIN field_definitions f ON f.id = v.field_id "
                "WHERE v.document_id = :d"), {"d": d.id})}
        t = truth[d.filename]
        for key, ftype in ftypes.items():
            expected = t.get(key)
            v = got.get(key)
            if expected is None:
                ok = v is None or v.status == "not_found"
            else:
                want = normalise(ftype, str(expected))
                have = v.value if v and v.status != "not_found" else None
                ok = (abs(float(have) - float(want)) < 0.011 if isinstance(want, float) and isinstance(have, (int, float))
                      else str(have).strip().lower() == str(want).strip().lower())
            per_field.setdefault(key, []).append(ok)
    scored = [x for v in per_field.values() for x in v]
    metrics = {"field_accuracy": sum(scored) / len(scored) if scored else None, "fields_scored": len(scored),
               "documents": len(documents), "per_field": {k: sum(v) / len(v) for k, v in per_field.items()},
               "cost_per_document_usd": cost / len(documents) if documents else 0}
    set_id = await latest_set_or_create(workspace_id, "invoices-synthetic")
    await _save_run(workspace_id, set_id, label, {"kind": "extraction", "documents": docs, "truth": "exact"},
                    metrics, cost, [])
    return metrics | {"run_cost_usd": round(cost, 4)}


async def latest_set_or_create(workspace_id: UUID, name: str) -> UUID:
    async with workspace_session(workspace_id) as s:
        existing = (await s.execute(text("SELECT id FROM eval_sets WHERE name = :n ORDER BY version DESC LIMIT 1"),
                                    {"n": name})).scalar()
        if existing:
            return existing
        return (await s.execute(text("INSERT INTO eval_sets (workspace_id, name, source) VALUES (:ws, :n, :src) "
                                     "RETURNING id"),
                                {"ws": workspace_id, "n": name, "src": "synthetic ground truth"})).scalar_one()


# ------------------------------------------------------------------ extraction
async def run_extraction(workspace_id: UUID, label: str, docs: int = 10) -> dict:
    """Run extraction on N contracts (as admin) and score against CUAD labels by span overlap."""
    set_id = await latest_set(workspace_id)
    from app.config import get_settings

    raw = get_settings().data_dir / "raw" / "cuad"
    labels = {d["title"]: d for d in json.loads((raw / "CUAD_v1.json").read_text("utf-8"))["data"]}
    by_file = {m["file"]: m["cuad_title"] for m in json.loads((raw / "selected" / "manifest.json").read_text("utf-8"))}
    from app.extract.service import find_quote

    async with workspace_session(workspace_id) as s:
        documents = list(await s.execute(text("SELECT id, filename FROM documents ORDER BY title LIMIT :n"),
                                         {"n": docs}))
        fields = {r.key: r.meta.get("cuad_label") for r in await s.execute(
            text("SELECT key, meta FROM field_definitions"))}
    correct = total = 0
    cost = 0.0
    per_field: dict[str, list[bool]] = {}
    for d in documents:
        summary = await extract_document(workspace_id, d.id, scope="admin")
        cost += summary["cost_usd"]
        async with workspace_session(workspace_id) as s:
            full = "\n\n".join(p.text for p in await s.execute(
                text("SELECT text FROM document_pages WHERE document_id = :d ORDER BY page_no"), {"d": d.id}))
            values = {r.key: r for r in await s.execute(text(
                "SELECT f.key, v.status, v.char_start, v.char_end FROM extracted_values v "
                "JOIN field_definitions f ON f.id = v.field_id WHERE v.document_id = :d"), {"d": d.id})}
        qas = {q["id"].split("__", 1)[1]: q for p in labels[by_file[d.filename]]["paragraphs"] for q in p["qas"]}
        for key, cuad in fields.items():
            qa = qas.get(cuad)
            if not qa:
                continue
            spans = [loc for a in qa["answers"] if (loc := find_quote(full, a["text"]))]
            v = values.get(key)
            if not spans:  # label says absent (or not locatable): correct if we say not found
                if qa["answers"]:
                    continue  # labelled but not locatable in our text: skip rather than guess
                ok = v is None or v.status == "not_found"
            else:
                ok = bool(v and v.char_start is not None and
                          any(s0 < v.char_end and v.char_start < s1 for s0, s1 in spans))
            per_field.setdefault(key, []).append(ok)
            correct += ok
            total += 1
        print(f"extracted {d.filename[:60]}  running accuracy {correct}/{total}", flush=True)
    metrics = {"field_accuracy": correct / total if total else None, "fields_scored": total, "documents": len(documents),
               "per_field": {k: sum(v) / len(v) for k, v in per_field.items()},
               "cost_per_document_usd": cost / len(documents) if documents else 0}
    await _save_run(workspace_id, set_id, label, {"kind": "extraction", "documents": docs}, metrics, cost, [])
    return metrics | {"run_cost_usd": round(cost, 4)}
