"""Tests for app/models.py: client settings, decoding records and the Ollama pin check. No network.

python -m pytest tests/unit/test_models.py -q
"""

from pathlib import Path

import pytest
from langchain_core.messages import HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

from app import models
from app.errors import InfraError
from app.models import MODELS, decoding_record, host_fingerprint, load_model, parse_parameters

MODELFILE = Path(__file__).resolve().parents[2] / "ollama" / "qwen3.5-9b-harness.Modelfile"
SHOW = (
    "temperature                    1\ntop_p                          0.95\ntop_k                          64\n"
    "min_p                          0\npresence_penalty               0\nfrequency_penalty              0\n"
    "repeat_penalty                 1\nnum_ctx                        32768\n"
    'stop                           "<|im_start|>"\nstop                           "<|im_end|>"'
)


def fake_ollama(version="0.40.0", digest="abc123", show=SHOW, name="harness-qwen3.5-9b:latest"):
    def handler(method, path, payload=None):
        if path == "/api/version":
            return {"version": version}
        if path == "/api/tags":
            return {"models": [{"name": name, "digest": digest}]}
        return {"parameters": show}

    return handler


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
    assert (model.thinking_level, model.seed, model.max_retries) == ("medium", 123, 1)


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


def test_decoding_record_states_requested_and_effective_values():
    assert decoding_record("gemini") == {
        "requested": {},
        "effective": {
            "temperature": 1.0,
            "top_p": 0.95,
            "top_k": 64,
            "presence_penalty": 0.0,
            "frequency_penalty": 0.0,
        },
    }
    assert decoding_record("qwen")["requested"] == {}
    assert decoding_record("qwen")["effective"] == {
        "temperature": 1.0,
        "top_p": 0.95,
        "top_k": 64,
        "min_p": 0.0,
        "presence_penalty": 0.0,
        "frequency_penalty": 0.0,
        "repeat_penalty": 1.0,
    }


def test_pinned_qwen_parameters_equal_the_modelfile():
    lines = MODELFILE.read_text().splitlines()
    params = {ln.split()[1]: float(ln.split()[2]) for ln in lines if ln.startswith("PARAMETER")}
    assert params == {k: float(v) for k, v in MODELS["qwen"]["pinned"]["parameters"].items()}


def test_parse_parameters_reads_numbers_strings_and_repeats():
    parsed = parse_parameters(SHOW)
    assert parsed["top_p"] == 0.95 and parsed["num_ctx"] == 32768
    assert parsed["stop"] == ["<|im_start|>", "<|im_end|>"]


def test_host_fingerprint_matches_the_pin(monkeypatch):
    monkeypatch.setitem(MODELS["qwen"]["pinned"], "digest", "abc123")
    monkeypatch.setattr(models, "_ollama", fake_ollama())
    fp = host_fingerprint("qwen")
    assert (fp["ollama_version"], fp["model_digest"], fp["parameters"]["num_ctx"]) == ("0.40.0", "abc123", 32768)


@pytest.mark.parametrize(
    "kw",
    [
        {"version": "0.41.0"},
        {"digest": "other"},
        {"name": "something-else:latest"},
        {"show": SHOW.replace("presence_penalty               0", "presence_penalty               1.5")},
        {"show": SHOW.replace("min_p                          0\n", "")},
    ],
)
def test_host_fingerprint_raises_version_mismatch(monkeypatch, kw):
    monkeypatch.setitem(MODELS["qwen"]["pinned"], "digest", "abc123")
    monkeypatch.setattr(models, "_ollama", fake_ollama(**kw))
    with pytest.raises(InfraError) as err:
        host_fingerprint("qwen")
    assert err.value.code == "version_mismatch" and err.value.counts_toward_cap is False


def test_unreachable_ollama_is_a_provider_error(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:9")
    with pytest.raises(InfraError) as err:
        host_fingerprint("qwen")
    assert err.value.code == "provider_error"


def test_host_fingerprint_is_empty_for_hosted_models():
    assert host_fingerprint("gemini") == {} and host_fingerprint("gemini-openrouter") == {}
