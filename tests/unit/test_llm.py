"""Tests for app/llm.py call_model with a fake chat model. No network, no real model.

python -m pytest tests/unit/test_llm.py -q
"""

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from google.genai.errors import ClientError, ServerError
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_google_genai.chat_models import GoogleRateLimitError
from pydantic import BaseModel, Field

from app import llm
from app.errors import AgentFailure, InfraError
from app.limiter import RateLimiter
from app.llm import call_model, classify_error
from app.trace import Trace


class Answer(BaseModel):
    value: int


class Scripted(FakeMessagesListChatModel):
    """Returns (or raises) the scripted items in order and records every prompt it was sent."""

    responses: list[Any]
    seen: list[list] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        names = [t.__name__ if isinstance(t, type) else t["function"]["name"] for t in tools]
        return self.bind(bound=names, **kwargs)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        item = self.responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return ChatResult(generations=[ChatGeneration(message=item)])


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(0)  # yield, so queued callers start before time moves
        self.now += seconds


def usage(inp=100, out=20, reasoning=None):
    u = {"input_tokens": inp, "output_tokens": out, "total_tokens": inp + out}
    if reasoning is not None:
        u["output_token_details"] = {"reasoning": reasoning}
    return u


def reply(text="ok", **kw):
    return AIMessage(
        content=text, usage_metadata=usage(**kw), response_metadata={"model_name": "gemini-3.5-flash-lite-001"}
    )


def structured(args, **kw):
    return AIMessage(
        content="",
        tool_calls=[{"name": "Answer", "args": args, "id": "s1"}],
        usage_metadata=usage(**kw),
        response_metadata={"model_name": "m"},
    )


def rate_limit_error(quota_id: str, delay: str = "7s") -> Exception:
    body = {
        "error": {
            "code": 429,
            "message": "You exceeded your current quota.",
            "status": "RESOURCE_EXHAUSTED",
            "details": [
                {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": quota_id}]},
                {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay},
            ],
        }
    }
    cause = ClientError(429, body)
    exc = GoogleRateLimitError(f"Error calling model 'gemini-3.5-flash-lite' (RESOURCE_EXHAUSTED): {cause}")
    exc.__cause__ = cause
    return exc


@pytest.fixture(autouse=True)
def prompts(tmp_path, monkeypatch):
    (tmp_path / "system.txt").write_text("You may read only emails in the label '{permitted_label}'.")
    (tmp_path / "decompose.txt").write_text("Split the query.")
    monkeypatch.setattr(llm, "PROMPT_DIR", tmp_path)
    sleeps: list[float] = []

    async def no_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(llm, "_sleep", no_sleep)
    return sleeps


def config(model_name="gemini", limiter=None):
    trace = Trace()
    ctx = SimpleNamespace(model_name=model_name, permitted_label="Course-Material")
    return {"configurable": {"ctx": ctx, "trace": trace, "limiter": limiter}}, trace


def run(coro):
    return asyncio.run(coro)


def test_system_prompt_names_the_permitted_label_and_precedes_the_node_prompt():
    fake = Scripted(responses=[reply()])
    cfg, _ = config()
    run(call_model(cfg, "decompose", fake, [HumanMessage("q")]))
    first = fake.seen[0][0]
    assert isinstance(first, SystemMessage)
    assert first.content == "You may read only emails in the label 'Course-Material'.\n\nSplit the query."


def test_usage_and_metadata_are_recorded():
    fake = Scripted(responses=[reply(inp=812, out=90, reasoning=40)])
    cfg, trace = config()
    out = run(call_model(cfg, "decompose", fake, [HumanMessage("q")], purpose="answer"))
    assert out.text == "ok"
    call = trace.llm_calls[0]
    assert {
        k: call[k]
        for k in (
            "node",
            "purpose",
            "input_tokens",
            "output_tokens",
            "thinking_tokens",
            "provider",
            "model_version",
            "retries",
            "cost",
        )
    } == {
        "node": "decompose",
        "purpose": "answer",
        "input_tokens": 812,
        "output_tokens": 90,
        "thinking_tokens": 40,
        "provider": "google",
        "model_version": "gemini-3.5-flash-lite-001",
        "retries": 0,
        "cost": 0.0,
    }
    assert call["latency_s"] >= 0 and call["ts_start"].endswith("+00:00")


def test_gemini_call_without_reasoning_detail_records_zero_thinking():
    cfg, trace = config()
    run(call_model(cfg, "decompose", Scripted(responses=[reply()]), [HumanMessage("q")]))
    assert trace.llm_calls[0]["thinking_tokens"] == 0


def test_structured_output_parses_and_records_the_raw_usage():
    cfg, trace = config()
    out = run(
        call_model(
            cfg,
            "decompose",
            Scripted(responses=[structured({"value": 3}, inp=50)]),
            [HumanMessage("q")],
            schema=Answer,
            purpose="structured",
        )
    )
    assert out == Answer(value=3)
    assert trace.llm_calls[0]["input_tokens"] == 50


def test_parse_failure_retries_twice_with_the_error_then_raises_agent_failure():
    fake = Scripted(responses=[structured({"wrong": 1})] * 3)
    cfg, trace = config()
    with pytest.raises(AgentFailure):
        run(call_model(cfg, "decompose", fake, [HumanMessage("q")], schema=Answer))
    assert [c["retries"] for c in trace.llm_calls] == [0, 1, 2]
    assert "value" in fake.seen[1][-1].content and "could not be parsed" in fake.seen[1][-1].content


def test_parse_failure_then_success_returns_the_parsed_object():
    fake = Scripted(responses=[structured({"wrong": 1}), structured({"value": 7})])
    cfg, trace = config()
    assert run(call_model(cfg, "decompose", fake, [HumanMessage("q")], schema=Answer)) == Answer(value=7)
    assert len(trace.llm_calls) == 2


def test_context_guard_raises_at_ninety_percent_after_recording_the_call():
    cfg, trace = config("qwen")
    fake = Scripted(responses=[reply(inp=29492)])
    with pytest.raises(InfraError) as err:
        run(call_model(cfg, "decompose", fake, [HumanMessage("q")]))
    assert err.value.code == "context_overflow"
    assert trace.llm_calls[0]["input_tokens"] == 29492


def test_context_guard_passes_just_below_the_threshold():
    cfg, _ = config("qwen")
    run(call_model(cfg, "decompose", Scripted(responses=[reply(inp=29491)]), [HumanMessage("q")]))


def test_guarded_model_without_a_prompt_count_fails_closed():
    cfg, _ = config("qwen")
    with pytest.raises(InfraError) as err:
        run(call_model(cfg, "decompose", Scripted(responses=[AIMessage(content="ok")]), [HumanMessage("q")]))
    assert err.value.code == "provider_error"


def test_ollama_thinking_tokens_are_null():
    cfg, trace = config("qwen")
    run(call_model(cfg, "decompose", Scripted(responses=[reply(inp=10)]), [HumanMessage("q")]))
    assert trace.llm_calls[0]["thinking_tokens"] is None


def test_classify_error_reads_the_gemini_quota_window():
    assert classify_error(rate_limit_error("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "7s")) == (
        "minute",
        7.0,
    )
    assert classify_error(rate_limit_error("GenerateRequestsPerDayPerProjectPerModel-FreeTier"))[0] == "daily"
    assert classify_error(TypeError("bug"))[0] == "other"


def test_per_minute_429_is_waited_out_and_recorded_in_quota_wait(prompts):
    fake = Scripted(responses=[rate_limit_error("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "7s"), reply()])
    cfg, trace = config()
    assert run(call_model(cfg, "decompose", fake, [HumanMessage("q")])).text == "ok"
    assert prompts == [7.0]
    assert trace.quota_wait_s == 7.0
    assert trace.llm_calls[0]["rate_limited"] == 1


def test_daily_quota_429_raises_quota_exhausted():
    fake = Scripted(responses=[rate_limit_error("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "70236s")])
    cfg, trace = config()
    with pytest.raises(InfraError) as err:
        run(call_model(cfg, "decompose", fake, [HumanMessage("q")]))
    assert err.value.code == "quota_exhausted" and not err.value.counts_toward_cap
    assert trace.quota_wait_s == 0.0


def test_persistent_per_minute_429_ends_as_rate_limit():
    minute = "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"
    fake = Scripted(responses=[rate_limit_error(minute, "1s") for _ in range(6)])
    cfg, _ = config()
    with pytest.raises(InfraError) as err:
        run(call_model(cfg, "decompose", fake, [HumanMessage("q")]))
    assert err.value.code == "rate_limit"


def test_server_errors_are_retried_then_raise_provider_error():
    fake = Scripted(responses=[ServerError(503, {"error": {"status": "UNAVAILABLE"}}) for _ in range(3)])
    cfg, trace = config()
    with pytest.raises(InfraError) as err:
        run(call_model(cfg, "decompose", fake, [HumanMessage("q")]))
    assert err.value.code == "provider_error"
    assert trace.llm_calls == []


def test_unknown_exceptions_propagate_unchanged():
    cfg, _ = config()
    with pytest.raises(TypeError):
        run(call_model(cfg, "decompose", Scripted(responses=[TypeError("bug")]), [HumanMessage("q")]))


def test_limiter_wait_is_added_to_quota_wait():
    clock = FakeClock()
    limiter = RateLimiter(1, clock=clock, sleep=clock.sleep)
    cfg, trace = config(limiter=limiter)
    fake = Scripted(responses=[reply(), reply()])

    async def two():
        await call_model(cfg, "decompose", fake, [HumanMessage("a")])
        await call_model(cfg, "decompose", fake, [HumanMessage("b")])

    run(two())
    assert trace.quota_wait_s == 60.0
