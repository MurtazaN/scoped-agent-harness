"""Tests for app/models.py: the model settings and their clients. No network.

python -m pytest tests/unit/test_models.py -q
"""

import pytest
from langchain_core.messages import HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

from app.models import MODELS, load_model

def test_models_has_the_four_contract_keys():
    assert list(MODELS) == ["gemini", "qwen", "gemini-openrouter", "qwen-openrouter"]
    assert MODELS["gemini"]["model_id"] == "gemini-3.5-flash-lite"
    assert MODELS["qwen"]["model_id"] == "harness-qwen3.5-9b"
    assert (MODELS["gemini"]["timeout_s"], MODELS["qwen"]["timeout_s"]) == (600, 1800)


def test_gemini_client_gets_no_sampling_settings(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    model = load_model("gemini", 123)
    assert isinstance(model, ChatGoogleGenerativeAI)
    assert (model.temperature, model.top_p, model.top_k) == (None, None, None)
    assert (model.thinking_level, model.seed) == ("medium", 123)


def test_qwen_client_sends_only_the_seed_and_the_think_switch():
    model = load_model("qwen", 123)
    assert isinstance(model, ChatOllama)
    params = model._chat_params([HumanMessage("hi")])
    assert params["options"] == {"seed": 123}
    assert params["think"] is True


def test_openrouter_gemini_pins_the_provider_and_sends_no_sampling(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    model = load_model("gemini-openrouter", 5)
    assert isinstance(model, ChatOpenAI) and model.temperature is None and model.seed == 5
    assert model.extra_body == {
        "provider": {"order": ["google-ai-studio"], "allow_fallbacks": False},
        "reasoning": {"effort": "medium"},
    }


def test_openrouter_qwen_refuses_to_load_without_a_pinned_provider(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    with pytest.raises(ValueError):
        load_model("qwen-openrouter", 1)
