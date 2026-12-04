"""Gateway: every call is metered, and caps block calls before any money is spent."""

import uuid

import pytest
from sqlalchemy import text

from app.config import get_settings
from app.db.session import dispose_engine, platform_session
from app.gateway import BudgetExceeded, CallContext, generate, stream

pytestmark = pytest.mark.db


@pytest.fixture
async def demo_user():
    async with platform_session() as s:
        uid = (
            await s.execute(text("INSERT INTO users (display_name) VALUES ('gateway test') RETURNING id"))
        ).scalar_one()
    yield uid
    async with platform_session() as s:
        await s.execute(text("DELETE FROM ai_calls WHERE user_id = :u"), {"u": uid})
        await s.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})
    await dispose_engine()


async def _calls(uid: uuid.UUID) -> list:
    async with platform_session() as s:
        return list(await s.execute(text("SELECT status, cost_usd, purpose FROM ai_calls WHERE user_id = :u "
                                         "ORDER BY created_at"), {"u": uid}))


async def test_generate_is_recorded_in_ledger(demo_user):
    ctx = CallContext(purpose="answer", user_id=demo_user, provider="fake")
    res = await generate(ctx, tier="fast", system="sys", user="hello", max_tokens=50)
    assert res.provider == "fake" and res.text
    rows = await _calls(demo_user)
    assert len(rows) == 1 and rows[0].status == "ok" and float(rows[0].cost_usd) > 0


async def test_stream_is_recorded_after_finishing(demo_user):
    ctx = CallContext(purpose="answer", user_id=demo_user, provider="fake")
    s = await stream(ctx, tier="fast", system="sys", user="hello", max_tokens=50)
    text_out = "".join([c async for c in s])
    assert text_out and s.result is not None and s.result.text == text_out
    assert [r.status for r in await _calls(demo_user)] == ["ok"]


async def test_session_cap_blocks_before_calling(demo_user):
    cap = get_settings().cap_session_daily_usd
    async with platform_session() as s:  # pretend this visitor already spent their daily allowance
        await s.execute(
            text("INSERT INTO ai_calls (user_id, purpose, provider, model, cost_usd, status) "
                 "VALUES (:u, 'answer', 'fake', 'fake-fast', :c, 'ok')"),
            {"u": demo_user, "c": cap},
        )
    ctx = CallContext(purpose="answer", user_id=demo_user, provider="fake")
    with pytest.raises(BudgetExceeded):
        await generate(ctx, tier="fast", system="sys", user="hello", max_tokens=50)
    assert [r.status for r in await _calls(demo_user)] == ["ok", "blocked"]
