"""Read-only platform views shown in the demo: costs, recent AI calls, budget and audit trail.
No visitor identities are exposed: only aggregate figures and anonymous rows."""

from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.auth import User, current_user
from app.config import get_settings
from app.db.session import platform_session, workspace_session

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/costs")
async def costs(days: int = 30, _: User = Depends(current_user)):
    days = max(1, min(days, 90))
    async with platform_session() as db:
        by_purpose = await db.execute(text(
            """
            SELECT purpose, provider, model, count(*) AS calls, sum(input_tokens) AS input_tokens,
                   sum(output_tokens) AS output_tokens, sum(cost_usd) AS cost_usd,
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50_ms,
                   percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95_ms
            FROM ai_calls WHERE status = 'ok' AND provider <> 'fake' AND created_at > now() - make_interval(days => :d)
            GROUP BY purpose, provider, model ORDER BY cost_usd DESC
            """), {"d": days})
        per_day = await db.execute(text(
            """
            SELECT date_trunc('day', created_at)::date AS day, sum(cost_usd) AS cost_usd, count(*) AS calls
            FROM ai_calls WHERE status = 'ok' AND provider <> 'fake' AND created_at > now() - make_interval(days => :d)
            GROUP BY 1 ORDER BY 1
            """), {"d": days})
        answers = (await db.execute(text(
            """
            SELECT count(*) AS answers, avg(cost_usd) AS avg_cost_per_answer
            FROM ai_calls WHERE purpose = 'answer' AND status = 'ok' AND provider <> 'fake' AND created_at > now() - make_interval(days => :d)
            """), {"d": days})).one()
        return {"by_model": [dict(r._mapping) for r in by_purpose], "per_day": [dict(r._mapping) for r in per_day],
                "answers": dict(answers._mapping)}


@router.get("/ai-calls")
async def recent_calls(_: User = Depends(current_user)):
    async with platform_session() as db:
        rows = await db.execute(text(
            "SELECT created_at, purpose, provider, model, input_tokens, output_tokens, cost_usd, latency_ms, status, "
            "scope FROM ai_calls WHERE provider <> 'fake' ORDER BY created_at DESC LIMIT 50"))
        return {"calls": [dict(r._mapping) for r in rows]}


@router.get("/budget")
async def budget(_: User = Depends(current_user)):
    s = get_settings()
    async with platform_session() as db:
        row = (await db.execute(text(
            """
            SELECT COALESCE(SUM(cost_usd) FILTER (WHERE scope = 'public' AND created_at >= date_trunc('day', now())), 0)
                     AS today_public,
                   COALESCE(SUM(cost_usd), 0) AS month_all
            FROM ai_calls WHERE provider <> 'fake' AND created_at >= date_trunc('month', now())
            """))).one()
    return {"today_public_usd": float(row.today_public), "daily_cap_usd": s.cap_global_daily_usd,
            "month_usd": float(row.month_all), "monthly_cap_usd": s.cap_global_monthly_usd,
            "session_daily_cap_usd": s.cap_session_daily_usd}


@router.get("/feedback")
async def feedback_summary(_: User = Depends(current_user)):
    """Thumbs up/down counts on the public sample workspaces. Counts only: questions and comments stay private."""
    async with platform_session() as db:
        demos = list(await db.execute(text("SELECT id, slug, name FROM workspaces WHERE is_public_demo ORDER BY name")))
    out = []
    for w in demos:
        async with workspace_session(w.id) as s:
            r = (await s.execute(text(
                "SELECT count(*) FILTER (WHERE rating = 'up') AS up, count(*) FILTER (WHERE rating = 'down') AS down "
                "FROM answer_feedback WHERE created_at > now() - interval '90 days'"))).one()
        out.append({"workspace": w.slug, "name": w.name, "up": r.up, "down": r.down})
    return {"workspaces": out}


@router.get("/audit")
async def audit_trail(_: User = Depends(current_user)):
    async with platform_session() as db:
        rows = await db.execute(text(
            "SELECT a.created_at, a.action, a.entity_type, w.slug AS workspace, "
            "       (a.details - 'ip') AS details "
            "FROM audit_log a LEFT JOIN workspaces w ON w.id = a.workspace_id "
            "WHERE w.is_public_demo IS DISTINCT FROM false "
            "ORDER BY a.created_at DESC LIMIT 50"))
        return {"events": [dict(r._mapping) for r in rows]}
