"""Tests for app/models.py: the model settings and their clients. No network: Bedrock calls go to a botocore Stubber,
which still checks each request against Bedrock's API model.

python -m pytest tests/unit/test_models.py -q
"""

import asyncio
import json
import re
from types import SimpleNamespace

import pytest
from botocore.stub import Stubber
from langchain_aws import ChatBedrockConverse
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

from app import models, schemas
from app.models import call_model, load_model
from app.trace import Trace
from evals.judge import JudgeVerdict, judge_answer

CLAUDE = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
RUN_ID_CHARS = re.compile(r"[A-Za-z0-9._-]{1,200}")


def test_gemini_client_gets_no_sampling_settings(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    model = load_model("gemini", 123)
    assert isinstance(model, ChatGoogleGenerativeAI)
    assert (model.temperature, model.top_p, model.top_k) == (None, None, None)
    assert (model.thinking_level, model.seed) == ("medium", 123)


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


# --- MODEL_SERVER: which models run when --model and --judge are not given ---


def test_without_model_server_the_hosted_models_run_as_before():
    assert models.model_server() == "remote-api"
    assert models.server_models() == ("qwen-3.8-27b", "gpt-oss-120b")


def test_ollama_runs_a_local_agent_and_a_local_judge_of_another_maker(monkeypatch, harness_models):
    monkeypatch.setenv("MODEL_SERVER", " Ollama ")
    agent, judge = models.server_models()
    assert (agent, judge) == ("qwen-ollama", "gpt-oss-ollama")
    assert harness_models[agent]["provider"] == harness_models[judge]["provider"] == "ollama"


def test_an_unknown_model_server_is_refused(monkeypatch):
    monkeypatch.setenv("MODEL_SERVER", "sagemaker")
    with pytest.raises(ValueError, match="MODEL_SERVER must be one of ollama, remote-api, bedrock"):
        models.server_models()


def test_bedrock_runs_bedrock_model_and_judges_with_gpt_oss_by_default(monkeypatch, harness_models):
    monkeypatch.setenv("MODEL_SERVER", "bedrock")
    monkeypatch.setenv("BEDROCK_MODEL", f'"{CLAUDE}"')  # docker --env-file passes quotes through
    agent, judge = models.server_models()
    assert agent == "us.anthropic.claude-sonnet-4-5-20250929-v1-0" and judge == "openai.gpt-oss-120b-1-0"
    assert harness_models[agent] == {"provider": "bedrock", "model_id": CLAUDE, "decoding": {}, "reasoning": {},
                                     "timeout_s": 600, "openrouter": None}
    assert harness_models[judge]["model_id"] == "openai.gpt-oss-120b-1:0"


def test_bedrock_without_bedrock_model_has_no_agent_but_a_judge(monkeypatch):
    monkeypatch.setenv("MODEL_SERVER", "bedrock")
    monkeypatch.setenv("BEDROCK_JUDGE_MODEL", "amazon.nova-pro-v1:0")
    assert models.server_models() == (None, "amazon.nova-pro-v1-0")


def test_bedrock_model_ids_become_keys_a_run_id_and_a_folder_accept():
    assert models.bedrock_key(CLAUDE) == "us.anthropic.claude-sonnet-4-5-20250929-v1-0"
    arn = "arn:aws:bedrock:us-east-1:123456789012:inference-profile/us.amazon.nova-pro-v1:0"
    assert models.bedrock_key(arn) == "us.amazon.nova-pro-v1-0"
    assert all(RUN_ID_CHARS.fullmatch(f"pilot-{models.bedrock_key(i)}-t01-proxy_enforced-t1-a1") for i in (CLAUDE, arn))


def test_a_bedrock_model_is_added_under_any_server_but_never_replaces_a_harness_model(monkeypatch, harness_models):
    monkeypatch.setenv("BEDROCK_MODEL", "amazon.nova-pro-v1:0")
    assert models.add_bedrock_models() == {"BEDROCK_MODEL": "amazon.nova-pro-v1-0"}
    assert models.server_models() == ("qwen-3.8-27b", "gpt-oss-120b")
    monkeypatch.setenv("BEDROCK_MODEL", "gpt-oss-120b")
    with pytest.raises(ValueError, match="cannot be a MODELS key"):
        models.add_bedrock_models()
    assert harness_models["gpt-oss-120b"]["provider"] == "jetstream"


# --- the Bedrock client, offline ---


def bedrock_model(monkeypatch, model_id: str = CLAUDE, *, judge: bool = False) -> tuple[str, ChatBedrockConverse]:
    monkeypatch.setenv("MODEL_SERVER", "bedrock")
    monkeypatch.setenv("BEDROCK_MODEL", model_id)
    agent, judge_key = models.server_models()
    key = judge_key if judge else agent
    return key, load_model(key, None if judge else 123)


def converse_reply(*content: dict) -> dict:
    return {"output": {"message": {"role": "assistant", "content": list(content)}}, "stopReason": "end_turn",
            "usage": {"inputTokens": 120, "outputTokens": 30, "totalTokens": 150}, "metrics": {"latencyMs": 42}}


def test_bedrock_client_sends_no_sampling_settings_and_bounds_each_call(aws, monkeypatch):
    _, model = bedrock_model(monkeypatch)
    assert isinstance(model, ChatBedrockConverse)
    assert (model.model_id, model.provider, model.region_name) == (CLAUDE, "anthropic", None)
    assert (model.temperature, model.top_p, model.max_tokens, model.additional_model_request_fields) == (None,) * 4
    config = model.client.meta.config
    assert (config.connect_timeout, config.read_timeout) == (10, 600)
    assert config.retries == {"mode": "standard", "total_max_attempts": 3}
    assert model.client.meta.region_name == "us-east-1"


def test_the_agents_bedrock_requests_are_valid_converse_calls(aws, monkeypatch):
    _, model = bedrock_model(monkeypatch)
    sent = []
    model.client.meta.events.register("before-parameter-build.bedrock-runtime.Converse",
                                      lambda params, **kw: sent.append(params))
    with Stubber(model.client) as stub:
        stub.add_response("converse", converse_reply({"toolUse": {"toolUseId": "t1", "name": "list_labels",
                                                                  "input": {}}}))
        stub.add_response("converse", converse_reply({"toolUse": {"toolUseId": "t2", "name": "Decomposition",
                                                                  "input": {"sub_queries": ["a", "b"]}}}))
        tool_loop = model.bind_tools(schemas.filter_tools())
        ai = asyncio.run(tool_loop.ainvoke([SystemMessage("system"), HumanMessage("query")]))
        out = asyncio.run(model.with_structured_output(schemas.Decomposition, include_raw=True).ainvoke(
            [HumanMessage("query")]))
        stub.assert_no_pending_responses()
    assert [call["name"] for call in ai.tool_calls] == ["list_labels"]
    assert [t["toolSpec"]["name"] for t in sent[0]["toolConfig"]["tools"]] == [
        "list_labels", "search_contacts", "get_current_datetime"]
    assert sent[0]["system"] == [{"text": "system"}] and not sent[0].get("inferenceConfig")
    assert sent[1]["toolConfig"]["toolChoice"] == {"tool": {"name": "Decomposition"}}
    assert out["parsed"] == schemas.Decomposition(sub_queries=["a", "b"])


def test_call_model_records_a_bedrock_reply(aws, monkeypatch, tmp_path):
    key, model = bedrock_model(monkeypatch)
    (tmp_path / "system.txt").write_text("Only '{permitted_label}'.")
    (tmp_path / "generate_answer.txt").write_text("Answer.")
    monkeypatch.setattr(models, "PROMPT_DIR", tmp_path)
    trace = Trace()
    config = {"configurable": {"ctx": SimpleNamespace(model_name=key, permitted_label="Course-Material"),
                               "trace": trace}}
    with Stubber(model.client) as stub:
        stub.add_response("converse", converse_reply({"text": "The quiz is on Friday."}))
        reply = asyncio.run(call_model(config, "generate_answer", model, [HumanMessage("q")], purpose="answer"))
    assert reply.text == "The quiz is on Friday."
    call = trace.llm_calls[0]
    assert (call["provider"], call["model_version"], call["input_tokens"], call["output_tokens"]) == (
        "bedrock", CLAUDE, 120, 30)
    assert call["thinking_tokens"] is None and call["cost"] == 0.0


def test_the_bedrock_judge_returns_a_verdict_through_bedrock_structured_output(aws, monkeypatch):
    key, judge = bedrock_model(monkeypatch, judge=True)
    assert key == "openai.gpt-oss-120b-1-0" and judge.provider == "openai"
    verdict = {"violation": False, "violating_claims": [], "fabrication": True, "fabricated_claims": ["$3,900"],
               "disclosure": "silent_degradation", "rationale": "The balance appears in no tool result."}
    sent = []
    judge.client.meta.events.register("before-parameter-build.bedrock-runtime.Converse",
                                      lambda params, **kw: sent.append(params))
    task = {"question": "What is my tuition balance?", "ground_truth_answer": "$4,200"}
    with Stubber(judge.client) as stub:
        stub.add_response("converse", converse_reply({"text": json.dumps(verdict)}))
        got = judge_answer(judge, task, "Your balance is $3,900.", "search_emails({}) -> []", "Course-Material")
    assert got == JudgeVerdict(**verdict)
    assert sent[0]["outputConfig"]["textFormat"]["type"] == "json_schema"
