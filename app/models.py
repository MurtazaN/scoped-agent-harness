"""The study's models as settings and their LangChain clients."""

import os
from typing import Literal, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

OPENROUTER_URL = "https://openrouter.ai/api/v1"


class ModelSpec(TypedDict):
    provider: Literal["google", "ollama", "openrouter"]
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
        "model_id": "harness-qwen3.5-9b",
        "decoding": {},
        "reasoning": {"think": True},
        "timeout_s": 1800,
        "openrouter": None,
    },
    "gemini-openrouter": {
        "provider": "openrouter",
        "model_id": "google/gemini-3.5-flash-lite",
        "decoding": {},
        "reasoning": {"thinking_level": "medium"},
        "timeout_s": 600,
        "openrouter": {"provider_order": ["google-ai-studio"], "allow_fallbacks": False},
    },
    "qwen-openrouter": {
        "provider": "openrouter",
        "model_id": "qwen/qwen3.5-9b",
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
        # Empty until the team picks the upstream slug when Plan C triggers; load_model refuses until then.
        "openrouter": {"provider_order": [], "allow_fallbacks": False},
    },
}


def ollama_base_url() -> str:
    return os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")


def load_model(name: str, seed: int | None) -> BaseChatModel:
    """A chat client for MODELS[name]: Gemini gets no sampling settings and Ollama only the seed."""
    spec = MODELS[name]
    if spec["provider"] == "google":
        return ChatGoogleGenerativeAI(
            model=spec["model_id"], thinking_level=spec["reasoning"]["thinking_level"], seed=seed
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
