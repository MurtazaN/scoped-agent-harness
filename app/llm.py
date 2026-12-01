"""The single choke point for model requests: prompts, timing, usage and the structured-output parse."""

import time
from pathlib import Path

from langchain_core.messages import AIMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from app.errors import AgentFailure
from app.models import MODELS
from app.trace import now_iso
from app.utils import retry

PROMPT_DIR = Path(__file__).parent / "prompts"


def load_prompt(name: str) -> str:
    """The text of app/prompts/<name>.txt."""
    return (PROMPT_DIR / f"{name}.txt").read_text(encoding="utf-8").strip()


def system_message(permitted_label: str, node: str) -> SystemMessage:
    """The system prompt with the permitted label filled in, followed by the node's instruction."""
    system = load_prompt("system").replace("{permitted_label}", permitted_label)
    return SystemMessage(content=f"{system}\n\n{load_prompt(node)}")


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


async def call_model(
    config: RunnableConfig,
    node: str,
    runnable,
    messages: list,
    *,
    schema: type[BaseModel] | None = None,
    purpose: str = "tool_loop",
) -> AIMessage | BaseModel:
    """The model's reply, or the parsed `schema` object; with a schema, pass the bare chat model as `runnable`."""
    c = config["configurable"]
    ctx, trace = c["ctx"], c["trace"]
    spec = MODELS[ctx.model_name]
    target = runnable.with_structured_output(schema, include_raw=True) if schema else runnable
    started, t0, waited = now_iso(), time.monotonic(), trace.quota_wait_s
    out = await retry(target.ainvoke, [system_message(ctx.permitted_label, node)] + list(messages), trace=trace)
    raw = out["raw"] if isinstance(out, dict) else out
    meta = getattr(raw, "response_metadata", None) or {}
    trace.add_llm_call(
        node=node,
        purpose=purpose,
        ts_start=started,
        latency_s=round(time.monotonic() - t0 - (trace.quota_wait_s - waited), 3),
        **_usage(raw, spec),
        cost=_cost(meta),
        provider=_provider(spec),
        model_version=meta.get("model_name") or meta.get("model"),
    )
    if schema is None:
        return out
    if out["parsed"] is None:
        error = out["parsing_error"] or ValueError("the reply held no structured output")
        raise AgentFailure(f"{node}: no parseable {schema.__name__}: {error}")
    return out["parsed"]
