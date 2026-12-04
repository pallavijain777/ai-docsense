"""Eval CLI.

  python -m app.evals build                         build the eval set from CUAD labels (free)
  python -m app.evals retrieval                     search quality for all three modes (free)
  python -m app.evals answers --label "v1" [--limit 20] [--judge fast|strong] [--provider anthropic]   (costs)
  python -m app.evals extraction --label "v1" [--docs 10]                                             (costs)
  python -m app.evals extraction --workspace invoices --label "v1"      exact ground truth, 24 invoices  (costs)
"""

import argparse
import asyncio
import json

from sqlalchemy import text

from app.db.session import dispose_engine, platform_session


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["build", "retrieval", "answers", "extraction"])
    ap.add_argument("--workspace", default="contracts")
    ap.add_argument("--label")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--docs", type=int, default=10)
    ap.add_argument("--judge", default="strong", choices=["fast", "strong"])
    ap.add_argument("--provider")
    a = ap.parse_args()

    async with platform_session() as s:
        ws = (await s.execute(text("SELECT id FROM workspaces WHERE slug = :s"), {"s": a.workspace})).scalar_one()

    if a.command == "build":
        from app.evals.build import build

        out = await build(ws)
    elif a.command == "retrieval":
        from app.evals.run import run_retrieval

        async with platform_session() as s:  # replace earlier retrieval runs so the chart shows one row each
            await s.execute(text("SELECT set_config('app.workspace_id', :w, true)"), {"w": str(ws)})
            await s.execute(text("DELETE FROM eval_runs WHERE config->>'kind' = 'retrieval'"))
        out = {}
        for mode, scope, label in (("vector", False, "Search: vector only"),
                                   ("hybrid", False, "Search: hybrid (vector + keyword)"),
                                   ("hybrid_rerank", False, "Search: hybrid + rerank"),
                                   ("hybrid_rerank", True, "Search: hybrid + rerank + document scoping")):
            out[label] = await run_retrieval(ws, mode, label, scope)
            print(label, json.dumps(out[label]), flush=True)
    elif a.command == "answers":
        from app.evals.run import run_answers

        out = await run_answers(ws, a.label or "Answers", a.limit, a.judge, a.provider)
    elif a.workspace == "invoices":
        from app.evals.run import run_invoice_extraction

        out = await run_invoice_extraction(ws, a.label or "Invoice extraction", a.docs if a.docs != 10 else 24)
    else:
        from app.evals.run import run_extraction

        out = await run_extraction(ws, a.label or "Extraction", a.docs)
    print(json.dumps(out, indent=2, default=str))
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
