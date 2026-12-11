"""The one door every AI call goes through.

1. Spending guard: before a call, its worst-case cost is checked against the caps. If the check itself
   fails (e.g. database down), the call is blocked: fail closed.
2. The provider is called (Claude or Azure OpenAI).
3. The cost ledger records the call: tokens, cost, latency, status.
"""

import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import text

from app.config import get_settings
from app.db.session import platform_session
from app.gateway.providers import Effort, Provider, ProviderError, Request, Tier, Usage, get_provider

Purpose = Literal["answer", "extract", "judge", "plan", "context", "other"]
Scope = Literal["public", "admin"]


class BudgetExceeded(RuntimeError):
    """A spending cap would be exceeded. The message is safe to show to visitors."""


@dataclass
class GenResult:
    text: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: int


@dataclass
class CallContext:
    purpose: Purpose
    workspace_id: UUID | None = None
    user_id: UUID | None = None
    scope: Scope = "public"
    provider: str | None = None  # None = workspace/app default


def _cost(price: tuple[float, float], usage: Usage) -> float:
    return (usage.input_tokens * price[0] + usage.output_tokens * price[1]) / 1_000_000


def _estimate(price: tuple[float, float], req: Request) -> float:
    return _cost(price, Usage(len(req.system + req.user) // 3, req.max_tokens))


async def _check_budget(ctx: CallContext, estimate: float) -> None:
    s = get_settings()
    try:
        async with platform_session() as db:
            row = (
                await db.execute(
                    text(
                        """
                        SELECT
                          COALESCE(SUM(cost_usd), 0) AS month_all,
                          COALESCE(SUM(cost_usd) FILTER (WHERE scope = 'public'
                              AND created_at >= date_trunc('day', now())), 0) AS day_public,
                          COALESCE(SUM(cost_usd) FILTER (WHERE scope = 'admin'
                              AND created_at >= date_trunc('day', now())), 0) AS day_admin,
                          COALESCE(SUM(cost_usd) FILTER (WHERE user_id = :u
                              AND created_at >= date_trunc('day', now())), 0) AS day_user
                        FROM ai_calls
                        WHERE created_at >= date_trunc('month', now())
                        """
                    ),
                    {"u": ctx.user_id},
                )
            ).one()
    except Exception as exc:  # fail closed
        raise BudgetExceeded("AI features are paused (spending check unavailable).") from exc

    if float(row.month_all) + estimate > s.cap_global_monthly_usd:
        raise BudgetExceeded("This demo has reached its monthly AI budget. Saved sample answers still work.")
    if ctx.scope == "public":
        if float(row.day_public) + estimate > s.cap_global_daily_usd:
            raise BudgetExceeded("This demo has reached today's AI budget. Saved sample answers still work.")
        if ctx.user_id and float(row.day_user) + estimate > s.cap_session_daily_usd:
            raise BudgetExceeded("You've reached today's limit for this demo session.")
    elif float(row.day_admin) + estimate > s.cap_admin_daily_usd:
        raise BudgetExceeded("Admin daily AI budget reached (CAP_ADMIN_DAILY_USD).")


async def _record(ctx: CallContext, provider: str, model: str, usage: Usage, cost: float, latency_ms: int,
                  status: str, error: str | None = None) -> None:
    async with platform_session() as db:
        await db.execute(
            text(
                """
                INSERT INTO ai_calls (workspace_id, user_id, purpose, provider, model, input_tokens, output_tokens,
                                      cost_usd, latency_ms, status, error, request_id, scope)
                VALUES (:ws, :u, :purpose, :provider, :model, :inp, :out, :cost, :lat, :status, :err, :rid, :scope)
                """
            ),
            {"ws": ctx.workspace_id, "u": ctx.user_id, "purpose": ctx.purpose, "provider": provider,
             "model": model, "inp": usage.input_tokens, "out": usage.output_tokens, "cost": cost,
             "lat": latency_ms, "status": status, "err": (error or "")[:500] or None,
             "rid": uuid.uuid4().hex, "scope": ctx.scope},
        )


async def _prepare(ctx: CallContext, req: Request) -> tuple[Provider, str, tuple[float, float]]:
    provider = get_provider(ctx.provider)
    model = provider.model(req.tier)
    price = provider.price(req.tier)
    if price is None:
        await _record(ctx, provider.name, model, Usage(0, 0), 0.0, 0, "blocked", "no price configured")
        raise BudgetExceeded(f"No price is configured for {provider.name} '{model}', so the call is blocked.")
    try:
        await _check_budget(ctx, _estimate(price, req))
    except BudgetExceeded as exc:
        await _record(ctx, provider.name, model, Usage(0, 0), 0.0, 0, "blocked", str(exc))
        raise
    return provider, model, price


async def generate(ctx: CallContext, *, tier: Tier, system: str, user: str, max_tokens: int = 2000,
                   json_schema: dict | None = None, effort: Effort = "low") -> GenResult:
    req = Request(tier=tier, system=system, user=user, max_tokens=max_tokens, json_schema=json_schema, effort=effort)
    provider, model, price = await _prepare(ctx, req)
    t = time.perf_counter()
    try:
        out, usage = await provider.generate(req)
    except Exception as exc:
        await _record(ctx, provider.name, model, Usage(0, 0), 0.0, int((time.perf_counter() - t) * 1000),
                      "error", repr(exc))
        raise ProviderError(str(exc)) from exc
    latency = int((time.perf_counter() - t) * 1000)
    cost = _cost(price, usage)
    await _record(ctx, provider.name, model, usage, cost, latency, "ok")
    return GenResult(out, provider.name, model, usage.input_tokens, usage.output_tokens, cost, latency)


class Streamed:
    """Iterate for text chunks; `.result` holds the GenResult after the stream finishes."""

    def __init__(self) -> None:
        self.result: GenResult | None = None
        self._iter: AsyncIterator[str] | None = None

    def __aiter__(self) -> AsyncIterator[str]:
        assert self._iter is not None
        return self._iter


async def stream(ctx: CallContext, *, tier: Tier, system: str, user: str, max_tokens: int = 2000,
                 effort: Effort = "low") -> Streamed:
    """Checks the budget up front (raises BudgetExceeded before any output), then streams."""
    req = Request(tier=tier, system=system, user=user, max_tokens=max_tokens, effort=effort)
    provider, model, price = await _prepare(ctx, req)
    handle = provider.stream(req)
    out = Streamed()

    async def gen() -> AsyncIterator[str]:
        t = time.perf_counter()
        parts: list[str] = []
        try:
            async for chunk in handle:
                parts.append(chunk)
                yield chunk
        except Exception as exc:
            await _record(ctx, provider.name, model, handle.usage or Usage(0, 0), 0.0,
                          int((time.perf_counter() - t) * 1000), "error", repr(exc))
            raise ProviderError(str(exc)) from exc
        latency = int((time.perf_counter() - t) * 1000)
        usage = handle.usage or Usage(len(req.system + req.user) // 4, len("".join(parts)) // 4)
        cost = _cost(price, usage)
        await _record(ctx, provider.name, model, usage, cost, latency, "ok")
        out.result = GenResult("".join(parts), provider.name, model, usage.input_tokens, usage.output_tokens,
                               cost, latency)

    out._iter = gen()
    return out
