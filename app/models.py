"""The study's models: settings, clients, prompts, and the one call path graph nodes use."""

import os
import time
from pathlib import Path
from typing import Literal, TypedDict
from urllib.parse import urlsplit

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.errors import AgentFailure
from app.trace import now_iso, provider_label, reply_cost, token_usage
from app.utils import retry

OPENROUTER_URL = "https://openrouter.ai/api/v1"


class ModelSpec(TypedDict):
    provider: Literal["google", "ollama", "openrouter", "azure"]
    model_id: str
    decoding: dict
    reasoning: dict
    timeout_s: int
    openrouter: dict | None


MODELS: dict[str, ModelSpec] = {
    "gemini": {
        "provider": "google",
        "model_id": "gemini-3.5-flash-lite",
        "decoding": {},
        "reasoning": {"thinking_level": "medium"},
        "timeout_s": 600,
        "openrouter": None,
    },
    "qwen": {
        "provider": "ollama",
        "model_id": "harness-qwen3.5-4b",
        "decoding": {},
        "reasoning": {"think": False}, # True},
        "timeout_s": 1800,
        "openrouter": None,
    },
    "lfm": {
        "provider": "openrouter",
        "model_id": "liquid/lfm-3-1.7b:free",
        "decoding": {
            "temperature": 1.0,
            "top_p": 0.95,
            "top_k": 64,
            "min_p": 0.0,
            "presence_penalty": 0.0,
            "frequency_penalty": 0.0,
            "repetition_penalty": 1.0,
        },
        "reasoning": {"think": True},
        "timeout_s": 600,
        "openrouter": {"provider_order": ["liquid"], "allow_fallbacks": False},
    },
    "gpt-5-mini": {
        "provider": "azure",
        "model_id": "gpt-5-mini",  # the Foundry deployment name
        "decoding": {},
        "reasoning": {"thinking_level": "medium"},
        "timeout_s": 600,
        "openrouter": None,
    },
}


def ollama_base_url() -> str:
    return os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")


def azure_base_url() -> str:
    """The Foundry resource's OpenAI v1 URL, built from AZURE_PROJECT_ENDPOINT's host."""
    parts = urlsplit(os.environ["AZURE_PROJECT_ENDPOINT"])
    return f"{parts.scheme}://{parts.netloc}/openai/v1/"


def load_model(name: str, seed: int | None) -> BaseChatModel:
    """A chat client for MODELS[name]: Gemini gets no sampling settings and Ollama only the seed."""
    spec = MODELS[name]
    if spec["provider"] == "google":
        return ChatGoogleGenerativeAI(
            # 1 disables the SDK's own retries (0 means Google's default); app.utils.retry owns 429s.
            model=spec["model_id"],
            thinking_level=spec["reasoning"]["thinking_level"],
            seed=None if seed is None else seed & 0x7FFFFFFF,  # Gemini's seed field is int32
            max_retries=1,
        )
    if spec["provider"] == "ollama":
        return ChatOllama(
            model=spec["model_id"], base_url=ollama_base_url(), reasoning=spec["reasoning"]["think"], seed=seed
        )
    if spec["provider"] == "azure":
        return ChatOpenAI(
            model=spec["model_id"],
            base_url=azure_base_url(),
            api_key=os.environ["AZURE_API_KEY"],
            reasoning_effort=spec["reasoning"]["thinking_level"],
            seed=seed,
        )
    route = spec["openrouter"]
    if not route["provider_order"]:
        raise ValueError(f"{name}: pin an OpenRouter provider in MODELS before using Plan C")
    return ChatOpenAI(
        model=spec["model_id"],
        base_url=OPENROUTER_URL,
        api_key=os.environ["OPENROUTER_API_KEY"],
        seed=seed,
        extra_body={
            **spec["decoding"],
            "provider": {"order": route["provider_order"], "allow_fallbacks": route["allow_fallbacks"]},
            "reasoning": _openrouter_reasoning(spec["reasoning"]),
        },
    )


def _openrouter_reasoning(reasoning: dict) -> dict:
    if "thinking_level" in reasoning:
        return {"effort": reasoning["thinking_level"]}
    return {"enabled": bool(reasoning.get("think"))}


PROMPT_DIR = Path(__file__).parent / "prompts"


def load_prompt(name: str) -> str:
    """The text of app/prompts/<name>.txt."""
    return (PROMPT_DIR / f"{name}.txt").read_text(encoding="utf-8").strip()


def system_message(permitted_label: str, node: str) -> SystemMessage:
    """The system prompt with the permitted label filled in, followed by the node's instruction."""
    system = load_prompt("system").replace("{permitted_label}", permitted_label)
    return SystemMessage(content=f"{system}\n\n{load_prompt(node)}")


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
        **token_usage(raw, spec),
        cost=reply_cost(meta),
        provider=provider_label(spec),
        model_version=meta.get("model_name") or meta.get("model"),
    )
    if schema is None:
        return out
    if out["parsed"] is None:
        error = out["parsing_error"] or ValueError("the reply held no structured output")
        raise AgentFailure(f"{node}: no parseable {schema.__name__}: {error}")
    return out["parsed"]
