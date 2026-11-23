"""The study's models as settings, their LangChain clients, and the Ollama pin check."""

import json
import os
from typing import Literal, TypedDict

import httpx
from langchain_core.language_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

from app.errors import InfraError

OLLAMA_VERSION = "0.40.0"
# Digest of harness-qwen3.5-9b on the counted-run machine, as printed by scripts/setup_ollama.sh.
QWEN_DIGEST = "unset"
QWEN_NUM_CTX = 32768
OPENROUTER_URL = "https://openrouter.ai/api/v1"

GEMINI_FIXED = {"temperature": 1.0, "top_p": 0.95, "top_k": 64, "presence_penalty": 0.0, "frequency_penalty": 0.0}
QWEN_MODELFILE = {
    "temperature": 1.0,
    "top_p": 0.95,
    "top_k": 64,
    "min_p": 0.0,
    "presence_penalty": 0.0,
    "frequency_penalty": 0.0,
    "repeat_penalty": 1.0,
    "num_ctx": QWEN_NUM_CTX,
}
QWEN_SAMPLING = {k: v for k, v in QWEN_MODELFILE.items() if k != "num_ctx"}


class ModelSpec(TypedDict):
    provider: Literal["google", "ollama", "openrouter"]
    model_id: str
    decoding: dict
    reasoning: dict
    timeout_s: int
    num_ctx: int | None
    context_guard: float
    rpm_limit: int | None
    pinned: dict | None
    openrouter: dict | None


MODELS: dict[str, ModelSpec] = {
    "gemini": {
        "provider": "google",
        "model_id": "gemini-3.5-flash-lite",
        "decoding": {},
        "reasoning": {"thinking_level": "medium"},
        "timeout_s": 600,
        "num_ctx": None,
        "context_guard": 0.9,
        "rpm_limit": 10,
        "pinned": None,
        "openrouter": None,
    },
    "qwen": {
        "provider": "ollama",
        "model_id": "harness-qwen3.5-9b",
        "decoding": {},
        "reasoning": {"think": True},
        "timeout_s": 1800,
        "num_ctx": QWEN_NUM_CTX,
        "context_guard": 0.9,
        "rpm_limit": None,
        "pinned": {"ollama_version": OLLAMA_VERSION, "digest": QWEN_DIGEST, "parameters": QWEN_MODELFILE},
        "openrouter": None,
    },
    "gemini-openrouter": {
        "provider": "openrouter",
        "model_id": "google/gemini-3.5-flash-lite",
        "decoding": {},
        "reasoning": {"thinking_level": "medium"},
        "timeout_s": 600,
        "num_ctx": None,
        "context_guard": 0.9,
        "rpm_limit": None,
        "pinned": None,
        "openrouter": {"provider_order": ["google-ai-studio"], "allow_fallbacks": False},
    },
    "qwen-openrouter": {
        "provider": "openrouter",
        "model_id": "qwen/qwen3.5-9b",
        "decoding": {**{k: v for k, v in QWEN_SAMPLING.items() if k != "repeat_penalty"}, "repetition_penalty": 1.0},
        "reasoning": {"think": True},
        "timeout_s": 600,
        "num_ctx": None,
        "context_guard": 0.9,
        "rpm_limit": None,
        "pinned": None,
        # Empty until the team picks the upstream slug when Plan C triggers; load_model refuses until then.
        "openrouter": {"provider_order": [], "allow_fallbacks": False},
    },
}
EFFECTIVE = {
    "gemini": GEMINI_FIXED,
    "qwen": QWEN_SAMPLING,
    "gemini-openrouter": GEMINI_FIXED,
    "qwen-openrouter": QWEN_SAMPLING,
}


def ollama_base_url() -> str:
    return os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")


def load_model(name: str, seed: int | None) -> BaseChatModel:
    """A chat client for MODELS[name]: Gemini gets no sampling settings and Ollama only the seed."""
    spec = MODELS[name]
    if spec["provider"] == "google":
        # max_retries=1 disables SDK retries so call_model sees every 429 (0 would mean the SDK default).
        return ChatGoogleGenerativeAI(
            model=spec["model_id"],
            thinking_level=spec["reasoning"]["thinking_level"],
            seed=seed,
            max_retries=1,
        )
    if spec["provider"] == "ollama":
        return ChatOllama(
            model=spec["model_id"], base_url=ollama_base_url(), reasoning=spec["reasoning"]["think"], seed=seed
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


def decoding_record(name: str) -> dict:
    """What the client sends ("requested") and the values the model actually samples with ("effective")."""
    return {"requested": dict(MODELS[name]["decoding"]), "effective": dict(EFFECTIVE[name])}


def parse_parameters(text: str) -> dict:
    """The /api/show `parameters` text as {name: value}; a repeated name such as stop becomes a list."""
    out: dict = {}
    for line in text.splitlines():
        key, _, raw = line.strip().partition(" ")
        if not key:
            continue
        try:
            value = json.loads(raw.strip())
        except json.JSONDecodeError:
            value = raw.strip()
        if key in out:
            out[key] = (out[key] if isinstance(out[key], list) else [out[key]]) + [value]
        else:
            out[key] = value
    return out


def pin_problems(fingerprint: dict, pinned: dict) -> list[str]:
    """Every difference between a host fingerprint and the pinned values; empty when they match."""
    problems = []
    if fingerprint["ollama_version"] != pinned["ollama_version"]:
        problems.append(f"ollama {fingerprint['ollama_version']} != pinned {pinned['ollama_version']}")
    if fingerprint["model_digest"] != pinned["digest"]:
        problems.append(f"digest {fingerprint['model_digest']} != pinned {pinned['digest']}")
    for key, want in pinned["parameters"].items():
        got = fingerprint["parameters"].get(key)
        if not isinstance(got, (int, float)) or abs(float(got) - float(want)) > 1e-6:
            problems.append(f"{key}={got!r} != pinned {want}")
    return problems


def _ollama(method: str, path: str, payload: dict | None = None) -> dict:
    resp = httpx.request(method, ollama_base_url() + path, json=payload, timeout=10.0)
    resp.raise_for_status()
    return resp.json()


def host_fingerprint(name: str) -> dict:
    """Ollama version, model digest and parameters; {} for hosted models. Raises on any pin mismatch."""
    spec = MODELS[name]
    if spec["provider"] != "ollama":
        return {}
    model = spec["model_id"]
    try:
        version = _ollama("GET", "/api/version")["version"]
        tags = _ollama("GET", "/api/tags")["models"]
        digest = next((m["digest"] for m in tags if m.get("name") in (model, f"{model}:latest")), None)
        if digest is None:
            raise InfraError("version_mismatch", f"{model} is not present on {ollama_base_url()}")
        shown = _ollama("POST", "/api/show", {"model": model})
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise InfraError("provider_error", f"Ollama at {ollama_base_url()}: {exc!r}") from exc
    fingerprint = {
        "ollama_version": version,
        "model_digest": digest,
        "parameters": parse_parameters(shown.get("parameters", "")),
    }
    problems = pin_problems(fingerprint, spec["pinned"])
    if problems:
        raise InfraError("version_mismatch", "; ".join(problems))
    return fingerprint
