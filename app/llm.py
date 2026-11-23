"""The single choke point for model requests: limiter, prompts, timing, usage, context guard, retries, errors."""

import asyncio
import re
import time
from pathlib import Path

from langchain_core.exceptions import ContextOverflowError, ModelError, ModelRateLimitError
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from app.errors import AgentFailure, InfraError
from app.models import MODELS
from app.trace import now_iso

PROMPT_DIR = Path(__file__).parent / "prompts"
PARSE_RETRIES = 2
RATE_LIMIT_WAITS = 5
PROVIDER_ATTEMPTS = 3
PROVIDER_BACKOFF_S = 5.0
DEFAULT_RETRY_S = 60.0
PROVIDER_MODULES = ("google", "openai", "ollama", "httpx", "httpcore")
REPROMPT = (
    "Your previous reply could not be parsed into the required structure.\nError: {error}\n"
    "Reply again with only the structured output."
)
_sleep = asyncio.sleep


def load_prompt(name: str) -> str:
    """The text of app/prompts/<name>.txt."""
    return (PROMPT_DIR / f"{name}.txt").read_text(encoding="utf-8").strip()


def system_message(permitted_label: str, node: str) -> SystemMessage:
    """The system prompt with the permitted label filled in, followed by the node's instruction."""
    system = load_prompt("system").replace("{permitted_label}", permitted_label)
    return SystemMessage(content=f"{system}\n\n{load_prompt(node)}")


def _chain(exc: BaseException) -> list[BaseException]:
    links: list[BaseException] = []
    while exc is not None and all(exc is not seen for seen in links) and len(links) < 8:
        links.append(exc)
        exc = exc.__cause__ or exc.__context__
    return links


def _is_429(exc: BaseException) -> bool:
    return (
        getattr(exc, "code", None) == 429
        or getattr(exc, "status_code", None) == 429
        or isinstance(exc, ModelRateLimitError)
    )


def _quota_details(links: list[BaseException]) -> tuple[list[str], float]:
    quota_ids, delay = [], None
    for exc in links:
        body = getattr(exc, "details", None)
        body = body[0] if isinstance(body, list) and len(body) == 1 else body
        error = body.get("error", body) if isinstance(body, dict) else {}
        for item in error.get("details", []) if isinstance(error, dict) else []:
            kind = str(item.get("@type", "")) if isinstance(item, dict) else ""
            if kind.endswith("QuotaFailure"):
                quota_ids += [str(v.get("quotaId", "")) for v in item.get("violations", [])]
            elif kind.endswith("RetryInfo"):
                match = re.fullmatch(r"([\d.]+)s", str(item.get("retryDelay", "")))
                delay = float(match.group(1)) if match else delay
    if delay is None:
        match = re.search(r"retry in ([\d.]+)s", " ".join(str(e) for e in links))
        delay = float(match.group(1)) if match else DEFAULT_RETRY_S
    return quota_ids, delay


def classify_error(exc: BaseException) -> tuple[str, float]:
    """("daily" | "minute" | "overflow" | "provider" | "other", seconds to wait) for a failed request."""
    links = _chain(exc)
    if any(isinstance(e, ContextOverflowError) for e in links):
        return "overflow", 0.0
    if any(_is_429(e) for e in links):
        quota_ids, delay = _quota_details(links)
        # Gemini names the window in QuotaFailure.quotaId; RetryInfo alone cannot tell day from minute.
        if any("PerDay" in q or "Daily" in q for q in quota_ids):
            return "daily", 0.0
        return "minute", delay
    if any(isinstance(e, (ModelError, OSError)) or type(e).__module__.split(".")[0] in PROVIDER_MODULES for e in links):
        return "provider", 0.0
    return "other", 0.0


def _provider(spec: dict) -> str:
    if spec["provider"] == "openrouter":
        return f"openrouter/{spec['openrouter']['provider_order'][0]}"
    return spec["provider"]


def _usage(raw, spec: dict) -> dict:
    usage = getattr(raw, "usage_metadata", None) or {}
    details = usage.get("output_token_details") or {}
    # Gemini omits the reasoning key when it thought 0 tokens; Ollama never splits thinking out.
    thinking = details.get("reasoning", 0 if spec["provider"] == "google" else None)
    return {
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "thinking_tokens": thinking,
    }


def _cost(meta: dict) -> float:
    return float((meta.get("token_usage") or {}).get("cost") or 0.0)


def _guard(spec: dict, input_tokens: int | None, node: str) -> None:
    limit = spec["num_ctx"]
    if limit is None:
        return
    if input_tokens is None:
        raise InfraError("provider_error", f"{node}: no prompt token count, so the context guard cannot run")
    if input_tokens >= spec["context_guard"] * limit:
        raise InfraError(
            "context_overflow", f"{node}: {input_tokens} prompt tokens >= {spec['context_guard']} x {limit}"
        )


async def _request(target, messages: list, *, trace, limiter, spec: dict, node: str, purpose: str, attempt: int):
    waits = failures = 0
    while True:
        if limiter is not None:
            await limiter.acquire(on_wait=trace.add_wait)
        started, t0 = now_iso(), time.monotonic()
        try:
            out = await target.ainvoke(messages)
        except Exception as exc:
            kind, delay = classify_error(exc)
            if kind == "daily":
                raise InfraError("quota_exhausted", str(exc)) from exc
            if kind == "overflow":
                raise InfraError("context_overflow", str(exc)) from exc
            if kind == "minute":
                if waits >= RATE_LIMIT_WAITS:
                    raise InfraError("rate_limit", str(exc)) from exc
                waits += 1
                trace.add_wait(delay)  # recorded first, so a run cancelled mid-wait still counts it
                await _sleep(delay)
                continue
            if kind == "provider":
                failures += 1
                if failures >= PROVIDER_ATTEMPTS:
                    raise InfraError("provider_error", str(exc)) from exc
                await _sleep(PROVIDER_BACKOFF_S * failures)
                continue
            raise
        raw = out["raw"] if isinstance(out, dict) else out
        usage = _usage(raw, spec)
        meta = getattr(raw, "response_metadata", None) or {}
        trace.add_llm_call(
            node=node,
            purpose=purpose,
            ts_start=started,
            latency_s=round(time.monotonic() - t0, 3),
            **usage,
            cost=_cost(meta),
            provider=_provider(spec),
            model_version=meta.get("model_name") or meta.get("model"),
            retries=attempt,
            rate_limited=waits,
        )
        _guard(spec, usage["input_tokens"], node)
        return out


async def call_model(
    config: RunnableConfig,
    node: str,
    runnable,
    messages: list,
    *,
    schema: type[BaseModel] | None = None,
    purpose: str = "tool_loop",
    retries: int = PARSE_RETRIES,
) -> AIMessage | BaseModel:
    """The model's reply, or the parsed `schema` object; with a schema, pass the bare chat model as `runnable`."""
    c = config["configurable"]
    ctx, trace, limiter = c["ctx"], c["trace"], c.get("limiter")
    spec = MODELS[ctx.model_name]
    target = runnable.with_structured_output(schema, include_raw=True) if schema else runnable
    head = [system_message(ctx.permitted_label, node)]
    convo, error = list(messages), None
    for attempt in range(retries + 1):
        out = await _request(
            target, head + convo, trace=trace, limiter=limiter, spec=spec, node=node, purpose=purpose, attempt=attempt
        )
        if schema is None:
            return out
        if out["parsed"] is not None:
            return out["parsed"]
        error = out["parsing_error"] or ValueError("the reply held no structured output")
        convo = convo + [HumanMessage(content=REPROMPT.format(error=str(error)[:1000]))]
    raise AgentFailure(f"{node}: no parseable {schema.__name__} after {retries + 1} attempts: {error}")
