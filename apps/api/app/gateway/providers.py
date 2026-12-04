"""Model providers behind one interface: Anthropic (Claude), Azure OpenAI, and a fake one for tests.

tier "fast"   → Claude Haiku 5.5 / your fast Azure deployment
tier "strong" → Claude Sonnet 5.5 / your strong Azure deployment
"""

import json
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Literal, Protocol

from app.config import get_settings

Tier = Literal["fast", "strong"]
Effort = Literal["low", "medium", "high"]

# USD per 1M tokens, from Anthropic's published price list (checked Nov 2026). Haiku price applies to
# prompts up to 100K tokens; ours are far smaller. Thinking tokens are billed as output tokens.
ANTHROPIC_PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
}


class ProviderError(RuntimeError):
    pass


@dataclass
class Usage:
    input_tokens: int
    output_tokens: int


@dataclass
class Request:
    tier: Tier
    system: str
    user: str
    max_tokens: int = 2000
    json_schema: dict | None = None
    effort: Effort = "low"


class Provider(Protocol):
    name: str

    def model(self, tier: Tier) -> str: ...
    def price(self, tier: Tier) -> tuple[float, float] | None: ...
    async def generate(self, req: Request) -> tuple[str, Usage]: ...
    def stream(self, req: Request) -> "StreamHandle": ...


class StreamHandle:
    """Async iterator of text chunks; `usage` is filled in once the stream ends."""

    def __init__(self, gen_factory: Callable[["StreamHandle"], AsyncIterator[str]]):
        self.usage: Usage | None = None
        self._gen = gen_factory(self)

    def __aiter__(self) -> AsyncIterator[str]:
        return self._gen


# ---------------------------------------------------------------- Anthropic
class AnthropicProvider:
    name = "anthropic"
    FALLBACK_BETA = "server-side-fallback-2026-07-01"

    def __init__(self) -> None:
        from anthropic import AsyncAnthropic

        s = get_settings()
        if s.anthropic_api_key:
            self._client = AsyncAnthropic(api_key=s.anthropic_api_key, max_retries=2, timeout=90)
        else:
            # Keyless: the SDK resolves credentials itself - an `ant auth login` profile on a developer machine,
            # or Workload Identity Federation env vars when hosted - so no static secret is stored in .env.
            self._client = AsyncAnthropic(max_retries=2, timeout=90)
        self._models = {"fast": s.anthropic_model_fast, "strong": s.anthropic_model_strong}

    def model(self, tier: Tier) -> str:
        return self._models[tier]

    def price(self, tier: Tier) -> tuple[float, float] | None:
        return ANTHROPIC_PRICES.get(self.model(tier))

    def _params(self, req: Request) -> dict:
        output_config: dict = {"effort": req.effort}
        if req.json_schema:
            output_config["format"] = {"type": "json_schema", "schema": req.json_schema}
        return {
            "model": self.model(req.tier),
            "max_tokens": req.max_tokens,
            "system": req.system,
            "messages": [{"role": "user", "content": req.user}],
            "output_config": output_config,
        }

    def _messages_api(self, req: Request):
        """Sonnet 5.5 gets server-side refusal fallback (routes a declined request to a fallback model)."""
        if self.model(req.tier) == "claude-sonnet-5-5":
            return self._client.beta.messages, {"betas": [self.FALLBACK_BETA], "extra_body": {"fallbacks": "default"}}
        return self._client.messages, {}

    @staticmethod
    def _usage(u) -> Usage:  # noqa: ANN001
        cached = (getattr(u, "cache_read_input_tokens", 0) or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0)
        return Usage(input_tokens=(u.input_tokens or 0) + cached, output_tokens=u.output_tokens or 0)

    @staticmethod
    def _check(msg) -> None:  # noqa: ANN001
        if msg.stop_reason == "refusal":
            raise ProviderError("The model declined this request.")

    async def generate(self, req: Request) -> tuple[str, Usage]:
        api, extra = self._messages_api(req)
        msg = await api.create(**self._params(req), **extra)
        self._check(msg)
        text = "".join(b.text for b in msg.content if b.type == "text")
        return text, self._usage(msg.usage)

    def stream(self, req: Request) -> StreamHandle:
        api, extra = self._messages_api(req)

        async def gen(handle: StreamHandle) -> AsyncIterator[str]:
            async with api.stream(**self._params(req), **extra) as s:
                async for chunk in s.text_stream:
                    yield chunk
                final = await s.get_final_message()
            self._check(final)
            handle.usage = self._usage(final.usage)

        return StreamHandle(gen)


# ---------------------------------------------------------------- Azure OpenAI
class AzureOpenAIProvider:
    name = "azure_openai"

    def __init__(self) -> None:
        from openai import AsyncAzureOpenAI

        s = get_settings()
        if not (s.azure_openai_endpoint and s.azure_openai_api_key):
            raise ProviderError("AZURE_OPENAI_ENDPOINT / AZURE_OPENAI_API_KEY are not set in .env")
        self._client = AsyncAzureOpenAI(
            azure_endpoint=s.azure_openai_endpoint, api_key=s.azure_openai_api_key,
            api_version=s.azure_openai_api_version, max_retries=2, timeout=90,
        )
        self._models = {"fast": s.azure_openai_deployment_fast, "strong": s.azure_openai_deployment_strong}
        self._prices = {
            "fast": (s.azure_price_fast_in_per_m, s.azure_price_fast_out_per_m),
            "strong": (s.azure_price_strong_in_per_m, s.azure_price_strong_out_per_m),
        }

    def model(self, tier: Tier) -> str:
        if not self._models[tier]:
            raise ProviderError(f"AZURE_OPENAI_DEPLOYMENT_{tier.upper()} is not set in .env")
        return self._models[tier]

    def price(self, tier: Tier) -> tuple[float, float] | None:
        pin, pout = self._prices[tier]
        return (pin, pout) if pin is not None and pout is not None else None

    def _params(self, req: Request) -> dict:
        p: dict = {
            "model": self.model(req.tier),
            "max_completion_tokens": req.max_tokens,
            "messages": [{"role": "system", "content": req.system}, {"role": "user", "content": req.user}],
        }
        if req.json_schema:
            p["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "output", "schema": req.json_schema, "strict": True},
            }
        return p

    async def generate(self, req: Request) -> tuple[str, Usage]:
        r = await self._client.chat.completions.create(**self._params(req))
        u = r.usage
        return r.choices[0].message.content or "", Usage(u.prompt_tokens if u else 0, u.completion_tokens if u else 0)

    def stream(self, req: Request) -> StreamHandle:
        async def gen(handle: StreamHandle) -> AsyncIterator[str]:
            s = await self._client.chat.completions.create(
                **self._params(req), stream=True, stream_options={"include_usage": True}
            )
            usage = Usage(0, 0)
            async for chunk in s:
                if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
                if chunk.usage:
                    usage = Usage(chunk.usage.prompt_tokens, chunk.usage.completion_tokens)
            handle.usage = usage

        return StreamHandle(gen)


# ---------------------------------------------------------------- Fake (tests, offline UI work)
class FakeProvider:
    name = "fake"
    responder: Callable[[Request], str] | None = None

    def model(self, tier: Tier) -> str:
        return f"fake-{tier}"

    def price(self, tier: Tier) -> tuple[float, float] | None:
        return (1.0, 1.0)

    def _reply(self, req: Request) -> str:
        if FakeProvider.responder:
            return FakeProvider.responder(req)
        return json.dumps({}) if req.json_schema else "This is a fake answer for offline testing."

    async def generate(self, req: Request) -> tuple[str, Usage]:
        out = self._reply(req)
        return out, Usage(len(req.system + req.user) // 4, len(out) // 4)

    def stream(self, req: Request) -> StreamHandle:
        async def gen(handle: StreamHandle) -> AsyncIterator[str]:
            out = self._reply(req)
            for i in range(0, len(out), 12):
                yield out[i:i + 12]
            handle.usage = Usage(len(req.system + req.user) // 4, len(out) // 4)

        return StreamHandle(gen)


_instances: dict[str, Provider] = {}


def get_provider(name: str | None = None) -> Provider:
    name = name or get_settings().default_provider
    if name not in _instances:
        cls = {"anthropic": AnthropicProvider, "azure_openai": AzureOpenAIProvider, "fake": FakeProvider}.get(name)
        if cls is None:
            raise ProviderError(f"Unknown provider '{name}'")
        _instances[name] = cls()
    return _instances[name]
