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
JETSTREAM_URL = "https://llm.jetstream-cloud.org/api"  # Open WebUI's OpenAI-compatible API


class ModelSpec(TypedDict):
    provider: Literal["google", "ollama", "openrouter", "azure", "jetstream", "bedrock"]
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
    "qwen-ollama": {
        "provider": "ollama",
        "model_id": "harness-qwen3.5-4b",
        "decoding": {},
        "reasoning": {"think": False}, # True},
        "timeout_s": 1800,
        "openrouter": None,
    },
    "gpt": {
        "provider": "azure",
        "model_id": "gpt-5-mini",  # the Foundry deployment name
        "decoding": {},
        "reasoning": {"thinking_level": "medium"},
        "timeout_s": 600,
        "openrouter": None,
    },
    "qwen-3.8-27b": {
        "provider": "jetstream",
        "model_id": "qwen-3.8-27b",
        "decoding": {},
        "reasoning": {},
        "timeout_s": 600,
        "openrouter": None,
    },
    "gpt-oss-120b": {
        "provider": "jetstream",
        "model_id": "gpt-oss-120b",
        "decoding": {},
        "reasoning": {"thinking_level": "high"},
        "timeout_s": 600,
        "openrouter": None,
    },
    "gemma4": {
        "provider": "jetstream",
        "model_id": "gemma-4-31b-it",
        "decoding": {},
        "reasoning": {},
        "timeout_s": 600,
        "openrouter": None,
    },
    "muse-glimmer": {
        "provider": "jetstream",
        "model_id": "muse-glimmer",
        "decoding": {},
        "reasoning": {},
        "timeout_s": 600,
        "openrouter": None,
    },
    "qwen4": {
        "provider": "jetstream",
        "model_id": "qwen4-35b-a3b",
        "decoding": {},
        "reasoning": {},
        "timeout_s": 600,
        "openrouter": None,
    },
    # Jetstream2 does not host it: serve it with your own vLLM and point JETSTREAM_BASE_URL there.
    "nemotron-3.5-lightning": {
        "provider": "jetstream",
        "model_id": "nemotron-3.5-lightning",
        "decoding": {},
        "reasoning": {},
        "timeout_s": 600,
        "openrouter": None,
    },
    # AWS Bedrock's OpenAI-compatible API: needs BEDROCK_BASE_URL and BEDROCK_API_KEY.
    "kimi-k2.5": {
        "provider": "bedrock",
        "model_id": "moonshotai.kimi-k2.5",
        "decoding": {},
        "reasoning": {},
        "timeout_s": 600,
        "openrouter": None,
    },
    "glm-5": {
        "provider": "bedrock",
        "model_id": "zai.glm-5",
        "decoding": {},
        "reasoning": {},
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


def jetstream_base_url() -> str:
    return os.environ.get("JETSTREAM_BASE_URL", JETSTREAM_URL).rstrip("/")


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
    if spec["provider"] == "jetstream":
        level = spec["reasoning"].get("thinking_level")
        return ChatOpenAI(
            model=spec["model_id"],
            base_url=jetstream_base_url(),
            api_key=os.environ["JETSTREAM_API_KEY"],
            seed=seed,
            **({"reasoning_effort": level} if level else {}),
        )
    if spec["provider"] == "bedrock":
        return ChatOpenAI(
            model=spec["model_id"],
            base_url=os.environ["BEDROCK_BASE_URL"].rstrip("/"),
            api_key=os.environ["BEDROCK_API_KEY"],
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
