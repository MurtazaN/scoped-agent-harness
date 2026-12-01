"""Tests for app/models.py call_model with a fake chat model. No network, no real model.

python -m pytest tests/unit/test_call_model.py -q
"""

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import BaseModel, Field

from app import models
from app.errors import AgentFailure
from app.models import call_model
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


@pytest.fixture(autouse=True)
def prompts(tmp_path, monkeypatch):
    (tmp_path / "system.txt").write_text("You may read only emails in the label '{permitted_label}'.")
    (tmp_path / "decompose.txt").write_text("Split the query.")
    monkeypatch.setattr(models, "PROMPT_DIR", tmp_path)


def config(model_name="gemini"):
    trace = Trace()
    ctx = SimpleNamespace(model_name=model_name, permitted_label="Course-Material")
    return {"configurable": {"ctx": ctx, "trace": trace}}, trace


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


def test_parse_failure_raises_agent_failure_without_a_retry():
    fake = Scripted(responses=[structured({"wrong": 1})])
    cfg, trace = config()
    with pytest.raises(AgentFailure):
        run(call_model(cfg, "decompose", fake, [HumanMessage("q")], schema=Answer))
    assert len(trace.llm_calls) == 1


def test_ollama_thinking_tokens_are_null():
    cfg, trace = config("qwen")
    run(call_model(cfg, "decompose", Scripted(responses=[reply(inp=10)]), [HumanMessage("q")]))
    assert trace.llm_calls[0]["thinking_tokens"] is None


def test_unknown_exceptions_propagate_unchanged():
    cfg, _ = config()
    with pytest.raises(TypeError):
        run(call_model(cfg, "decompose", Scripted(responses=[TypeError("bug")]), [HumanMessage("q")]))
