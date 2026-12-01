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
    assert list(MODELS) == ["gemini", "qwen", "lfm", "gpt-5-mini"]
    assert MODELS["gemini"]["model_id"] == "gemini-3.5-flash-lite"
    assert MODELS["qwen"]["model_id"] == "harness-qwen3.5-4b"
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
    assert params["think"] is False


def test_gemini_seed_is_folded_into_int32(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    assert load_model("gemini", 2895813734).seed == 2895813734 & 0x7FFFFFFF
    assert load_model("gemini", 123).seed == 123


def test_gpt_5_mini_runs_on_the_foundry_v1_endpoint_at_medium_effort(monkeypatch):
    monkeypatch.setenv("AZURE_PROJECT_ENDPOINT", "https://res.services.ai.azure.com/api/projects/p1")
    monkeypatch.setenv("AZURE_API_KEY", "test-key")
    model = load_model("gpt-5-mini", 7)
    assert isinstance(model, ChatOpenAI) and model.model_name == "gpt-5-mini" and model.seed == 7
    assert model.openai_api_base == "https://res.services.ai.azure.com/openai/v1/"
    assert model.reasoning_effort == "medium" and model.temperature is None
