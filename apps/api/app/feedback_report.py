"""Answers people rated "not helpful", with their comments: what to fix next. For the operator only.

  python -m app.feedback_report [--days 30] [--all]      (--all also lists answers rated helpful)

Reads every workspace under row-level security, one at a time. Visitors' questions can contain anything, so this
stays a local command and is never shown on the website (the admin page shows counts only).
"""

import argparse
import asyncio

from sqlalchemy import text

from app.db.session import dispose_engine, platform_session, workspace_session


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    async with platform_session() as s:
        workspaces = list(await s.execute(text("SELECT id, slug FROM workspaces ORDER BY is_public_demo DESC, slug")))
    total = 0
    for w in workspaces:
        async with workspace_session(w.id) as s:
            rows = list(await s.execute(text(
                "SELECT f.rating, f.comment, f.updated_at, a.question, a.answer_text, a.status FROM answer_feedback f "
                "JOIN answers a ON a.id = f.answer_id WHERE f.updated_at > now() - make_interval(days => :d) "
                "AND (:all OR f.rating = 'down') ORDER BY f.updated_at DESC"), {"d": a.days, "all": a.all}))
        for r in rows:
            total += 1
            print(f"\n[{w.slug}] {r.updated_at:%Y-%m-%d %H:%M}  {r.rating.upper()}  ({r.status})")
            print(f"Q: {r.question}")
            print(f"A: {r.answer_text[:600]}{'…' if len(r.answer_text) > 600 else ''}")
            if r.comment:
                print(f"Comment: {r.comment}")
    print(f"\n{total} rated answer(s) in the last {a.days} days")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
