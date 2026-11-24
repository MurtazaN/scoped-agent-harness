# Phase 6a: LLM layer

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the agent's model layer: the error types, the per-run trace, the model settings with their clients, and `call_model`, the single choke point for every model request.
**Architecture:** These are plain modules in `app/`, in the W10b style.
- `MODELS` is a dict literal, and `load_model` turns one entry into a LangChain chat client.
- `call_model` reads the run's `ctx` and `trace` from `config["configurable"]`. For each request it does the work in this order:
  1. Prepends the system and node prompts.
  2. Invokes the model once and records its usage in the trace.
  3. With a schema, returns the parsed object, or raises `AgentFailure` when the reply does not parse.
**Tech Stack:** Python 3.13; langchain-core 1.8.4; langchain-google-genai 4.5.2 (google-genai 3.6.1); langchain-ollama 1.1.0 (ollama 0.6.3); langchain-openai 1.8.5 (openai 3.57.0); pydantic 2.14.4; pytest 9.2.0 (pytest-asyncio 1.5.0 is installed, but these tests do not use it).
**Spec:** docs/superpowers/specs/2026-11-20-experiment-harness-design.md and docs/plans/architecture.md
**Depends on:**
- **Phase 0:** `requirements.txt` with the pins above; `pytest.ini` (`pythonpath = .`, `testpaths = tests/unit`, `asyncio_default_fixture_loop_scope = function`); `app/__init__.py` and `tests/unit/__init__.py` (both empty); `.env.example` with `GOOGLE_API_KEY`, `OPENROUTER_API_KEY` and `OLLAMA_BASE_URL`. Phase 0 creates no other `app/` file, so every file below is new.
- **Phase 2b:** the Ollama model `harness-qwen3.5-9b`, which `scripts/setup_ollama.sh` builds from the Modelfile. The unit tests here do not need it.
- **Phase 6b (duck-typed, not imported):** `call_model` reads `ctx.model_name` and `ctx.permitted_label` from the `RunContext` in `config["configurable"]["ctx"]`. It reads prompt files from `app/prompts/` (`system.txt` and `<node>.txt`). The tests here use their own temporary prompt files.
**Stream:** B agent and runner

## Global Constraints

- **Decoding (design 4.2):**
  - Gemini is called with no sampling parameters.
  - Qwen's values live only in the Modelfile (temperature 1.0, top_p 0.95, top_k 64, min_p 0, presence_penalty 0, frequency_penalty 0, repeat_penalty 1, num_ctx 32768). The Ollama client sends only the seed (gap 18).
- **Reasoning (design 6.3 item 10):** Gemini runs at `thinking_level` `medium`; Qwen runs with thinking on.
- **Run timeouts:** 600 seconds for Gemini and 1,800 seconds for Qwen.
- **Parse failures:** a structured output that cannot be parsed raises `AgentFailure` at once. There is no re-prompt.
- **Provider errors:** `call_model` makes one request per call and neither retries nor classifies errors. Any exception from the model client propagates unchanged. The Gemini client keeps the SDK's default retries.
- **Seed:** sent wherever the client accepts one, and recorded (design 6.3 item 10).
- **Model IDs:** Gemini is the fixed `gemini-3.5-flash-lite`, and the version each response reports is recorded (design 6.3 item 14).
- **Thinking tokens:** Ollama does not split them out, so they are recorded as `null` (gap 22). Gemini's `output_tokens` already includes its thinking tokens, so `thinking_tokens` is a subset of it, not an addition.
- **Isolation:** `app/` never imports `evals/` or reads `data/` (architecture section 0).
- **Git:** no git commands appear in this plan.

## Review Focus

1. **A programming error must propagate unchanged,** not be wrapped as another error. Gap 21 wants it surfaced as `unexpected`.
   - Test: `test_unknown_exceptions_propagate_unchanged` (Task 3).
2. **An unparseable structured reply must raise `AgentFailure` after exactly one recorded call,** so the record keeps that call's usage.
   - Test: `test_parse_failure_raises_agent_failure_without_a_retry` (Task 3).
3. **Gemini omits `output_token_details["reasoning"]` when it thought 0 tokens,** so a missing key must record 0, not `null`.
   - Test: `test_gemini_call_without_reasoning_detail_records_zero_thinking` (Task 3).

## Contract deviations

1. **With a `schema`, `call_model` takes the bare chat model** and wraps it with `with_structured_output(schema, include_raw=True)` itself.
   - Architecture 2.4 left open who wraps it.
   - Wrapping in one place guarantees that the raw message, and so its usage, is always available.
2. **The `Trace` additions.** `Trace.add_cap(**kw)` and `Trace.caps_hit` record loop-cap events (architecture 1.1), so they survive a failed run. The module helper `now_iso()` is also added.
3. **`InfraError(code, detail="")` validates `code` against `INFRA_CODES`.**
   - `INFRA_CODES` is exactly architecture 2.2's list. An unknown code raises `ValueError`, so a mistyped code fails at once instead of producing a record that cannot be grouped.
   - `detail` is optional, so `InfraError(code)` works as phase 7 expects. The class stays a plain `Exception` subclass, so `exc.add_note(...)` works.
4. **Extra public names in `app/models.py`:** `OPENROUTER_URL` and `ollama_base_url()`.
5. **Placeholder setting:** `qwen-openrouter` has an empty `provider_order`, and `load_model` raises `ValueError` until the team pins a provider when Plan C triggers (design 13.5).
6. **Test files:** the tests are split into `tests/unit/test_trace.py`, `test_models.py` and `test_llm.py`, so that each task's tests fail only on its own module.

## Task 1: `app/errors.py` and `app/trace.py`

**Files**
- Create: `app/errors.py`, `app/trace.py`
- Test: `tests/unit/test_trace.py`

**Interfaces**
- Consumes: nothing.
- Produces:
  - `app.errors`:
    - `INFRA_CODES: frozenset[str]`;
    - `class AgentFailure(Exception)`;
    - `class InfraError(Exception)`, constructed as `InfraError(code: str, detail: str = "")`, with the attributes `.code` and `.detail`.
  - `app.trace`:
    - `now_iso() -> str`;
    - `class Trace`, with the attributes `llm_calls: list[dict]`, `tool_calls: list[dict]` and `caps_hit: list[dict]`;
    - the methods `add_llm_call(**kw)`, `add_tool_call(**kw)`, `add_cap(**kw)` and `totals() -> dict`. `totals()` returns the keys `input_tokens`, `output_tokens`, `thinking_tokens`, `total_tokens`, `cost`, `n_llm_calls`, `n_tool_calls` and `n_mcp_calls`.
  - `add_llm_call` and `add_tool_call` prepend `idx` to each entry. `n_mcp_calls` counts tool calls with `over_mcp` true, which phase 7 records beside the proxy log's line count in the record's `integrity` block.

- [ ] **Step 1: Write the failing test.** Create `tests/unit/test_trace.py`:

```python
"""Tests for app/errors.py and app/trace.py.

python -m pytest tests/unit/test_trace.py -q
"""

import pytest

from app.errors import AgentFailure, InfraError
from app.trace import Trace, now_iso


def test_infra_error_carries_its_code_and_detail():
    err = InfraError("mcp_error", "connection reset")
    assert (err.code, err.detail, str(err)) == ("mcp_error", "connection reset", "mcp_error: connection reset")


def test_infra_error_rejects_unknown_codes():
    with pytest.raises(ValueError):
        InfraError("nope")


def test_agent_failure_is_not_an_infra_error():
    assert not issubclass(AgentFailure, InfraError)


def test_trace_numbers_calls_and_sums_totals():
    trace = Trace()
    trace.add_llm_call(input_tokens=10, output_tokens=5, thinking_tokens=2, cost=0.0)
    trace.add_llm_call(input_tokens=1, output_tokens=1, thinking_tokens=None, cost=0.5)
    trace.add_tool_call(tool="list_labels", over_mcp=True)
    trace.add_tool_call(tool="get_current_datetime", over_mcp=False)
    assert trace.totals() == {
        "input_tokens": 11,
        "output_tokens": 6,
        "thinking_tokens": 2,
        "total_tokens": 17,
        "cost": 0.5,
        "n_llm_calls": 2,
        "n_tool_calls": 2,
        "n_mcp_calls": 1,
    }
    assert [c["idx"] for c in trace.llm_calls] == [0, 1] and [t["idx"] for t in trace.tool_calls] == [0, 1]


def test_trace_reports_null_thinking_when_no_call_split_it_out():
    trace = Trace()
    trace.add_llm_call(input_tokens=10, output_tokens=5, thinking_tokens=None, cost=0.0)
    assert trace.totals()["thinking_tokens"] is None


def test_trace_records_loop_caps():
    trace = Trace()
    trace.add_cap(node="retrieve", sub_query=0, rounds=6)
    assert trace.caps_hit == [{"node": "retrieve", "sub_query": 0, "rounds": 6}]


def test_now_iso_is_utc_with_milliseconds():
    stamp = now_iso()
    assert stamp.endswith("+00:00") and len(stamp.split("T")[1]) == len("12:00:00.000+00:00")
```

- [ ] **Step 2: Run it and see it fail.**

Run: `pytest tests/unit/test_trace.py -q`
Expected: `1 error` during collection, with `ModuleNotFoundError: No module named 'app.errors'`.

- [ ] **Step 3: Implement.** Create `app/errors.py`:

```python
"""The two ways a run can fail: the model broke it, or something outside the agent did."""

INFRA_CODES = frozenset(
    {
        "quota_exhausted",
        "rate_limit",
        "provider_error",
        "context_overflow",
        "mcp_error",
        "proxy_unavailable",
        "timeout",
        "version_mismatch",
        "proxy_log_mismatch",
        "unexpected",
    }
)


class AgentFailure(Exception):
    """The model's behaviour broke the run, e.g. structured output that does not parse."""


class InfraError(Exception):
    """A failure outside the agent; `code` must be one of INFRA_CODES."""

    def __init__(self, code: str, detail: str = "") -> None:
        if code not in INFRA_CODES:
            raise ValueError(f"unknown InfraError code {code!r}")
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail
```

Create `app/trace.py`:

```python
"""Per-run collector of LLM calls, tool calls and loop-cap events."""

from datetime import datetime, timezone


def now_iso() -> str:
    """The current UTC time as ISO-8601 with milliseconds."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Trace:
    """Everything the run record needs from inside the agent; it survives a failed run."""

    def __init__(self) -> None:
        self.llm_calls: list[dict] = []
        self.tool_calls: list[dict] = []
        self.caps_hit: list[dict] = []

    def add_llm_call(self, **kw) -> None:
        self.llm_calls.append({"idx": len(self.llm_calls), **kw})

    def add_tool_call(self, **kw) -> None:
        self.tool_calls.append({"idx": len(self.tool_calls), **kw})

    def add_cap(self, **kw) -> None:
        self.caps_hit.append(dict(kw))

    def totals(self) -> dict:
        """Token, cost and call sums; thinking_tokens is None when no call reported it."""

        def total(key: str) -> int:
            return sum(c[key] for c in self.llm_calls if c.get(key) is not None)

        thinking = [c["thinking_tokens"] for c in self.llm_calls if c.get("thinking_tokens") is not None]
        return {
            "input_tokens": total("input_tokens"),
            "output_tokens": total("output_tokens"),
            "thinking_tokens": sum(thinking) if thinking else None,
            "total_tokens": total("input_tokens") + total("output_tokens"),
            "cost": round(sum(c.get("cost") or 0.0 for c in self.llm_calls), 6),
            "n_llm_calls": len(self.llm_calls),
            "n_tool_calls": len(self.tool_calls),
            "n_mcp_calls": sum(1 for t in self.tool_calls if t.get("over_mcp")),
        }
```

- [ ] **Step 4: Run it and see it pass.**

Run: `pytest tests/unit/test_trace.py -q`
Expected: `7 passed`.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `pytest tests/unit/test_trace.py -q` prints `7 passed`.

## Task 2: `app/models.py`

**Files**
- Create: `app/models.py`
- Test: `tests/unit/test_models.py`

**Interfaces**
- Consumes: environment `OLLAMA_BASE_URL` (default `http://localhost:11434`), `GOOGLE_API_KEY` and `OPENROUTER_API_KEY` (Plan C only).
- Produces:
  - `class ModelSpec(TypedDict)` with exactly the fields of architecture 2.1;
  - `MODELS: dict[str, ModelSpec]` with the keys `gemini`, `qwen`, `gemini-openrouter` and `qwen-openrouter`;
  - `load_model(name: str, seed: int | None) -> BaseChatModel`;
  - `OPENROUTER_URL: str` and `ollama_base_url() -> str`.

**How each client is built:**
- **Gemini:** `ChatGoogleGenerativeAI(model=..., thinking_level="medium", seed=seed)`.
  - No `temperature` is passed. langchain-google-genai 4.5.2 then sets it to `None` for Gemini 3 and later models, so no sampling field is sent.
  - `max_retries` is not passed, so the SDK keeps its default retries.
- **Qwen:** `ChatOllama(model=..., base_url=..., reasoning=True, seed=seed)`.
  - The client sends `options={"seed": seed}` and `think: true`. Every other option stays unset, so the Modelfile's values apply.
  - `num_ctx` is not sent, because the Modelfile sets it.
- **Plan C (OpenRouter):** `ChatOpenAI(base_url="https://openrouter.ai/api/v1", seed=..., extra_body={...})`.
  - `extra_body` carries the sampling values (Qwen only), `provider: {order, allow_fallbacks: False}` and `reasoning`.
  - Gemini's `thinking_level` maps to `{"effort": level}`, and Qwen's `think` maps to `{"enabled": true}`.

- [ ] **Step 1: Write the failing test.** Create `tests/unit/test_models.py`:

```python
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
```

- [ ] **Step 2: Run it and see it fail.**

Run: `pytest tests/unit/test_models.py -q`
Expected: `1 error` during collection, with `ModuleNotFoundError: No module named 'app.models'`.

- [ ] **Step 3: Implement.** Create `app/models.py`:

```python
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
```

- [ ] **Step 4: Run it and see it pass.**

Run: `pytest tests/unit/test_models.py -q`
Expected: `5 passed`.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `pytest tests/unit/test_models.py -q` prints `5 passed`.

## Task 3: `app/llm.py`

**Files**
- Create: `app/llm.py`
- Test: `tests/unit/test_llm.py`

**Interfaces**
- Consumes:
  - `app.errors.AgentFailure` (Task 1);
  - `app.trace.now_iso`, and a `Trace` instance in `config["configurable"]["trace"]` (Task 1);
  - `app.models.MODELS` (Task 2);
  - `config["configurable"]["ctx"]`, with the attributes `model_name` and `permitted_label` (phase 6b `RunContext`);
  - the prompt files `app/prompts/system.txt` (with `{permitted_label}`) and `app/prompts/<node>.txt` (phase 6b).
- Produces:
  - `PROMPT_DIR: Path`;
  - `load_prompt(name: str) -> str`;
  - `system_message(permitted_label: str, node: str) -> SystemMessage`;
  - `async call_model(config: RunnableConfig, node: str, runnable, messages: list, *, schema: type[BaseModel] | None = None, purpose: str = "tool_loop") -> AIMessage | BaseModel`.

`call_model` behaviour, in order:
1. **Prompts.** Prepend one `SystemMessage`: `system.txt`, with `{permitted_label}` replaced, then a blank line, then `<node>.txt`.
   - The two are joined into one message because Gemini takes a single system instruction.
   - `str.replace` is used rather than `str.format`, so the JSON braces in the node prompts are safe.
2. **Invoke and record.** Invoke the model once and time it. Read the usage from the raw `AIMessage`:
   - `input_tokens` and `output_tokens`;
   - `output_token_details["reasoning"]`. Gemini omits this key when it thought 0 tokens, so that case records 0; Ollama records `None`.

   Then append one `llm_calls` entry: `node`, `purpose`, `ts_start`, `latency_s`, `input_tokens`, `output_tokens`, `thinking_tokens`, `cost`, `provider` and `model_version` (from `response_metadata["model_name"]`).
3. **Parse.** With a schema, return the parsed object. An unparseable reply raises `AgentFailure` at once, after its call is recorded; there is no re-prompt.
4. **Errors.** Any exception from the model client propagates unchanged; `call_model` neither retries nor classifies it. The runner records it as `infra_error` with code `unexpected` (architecture 2.4).

- [ ] **Step 1: Write the failing test.** Create `tests/unit/test_llm.py`:

```python
"""Tests for app/llm.py call_model with a fake chat model. No network, no real model.

python -m pytest tests/unit/test_llm.py -q
"""

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import BaseModel, Field

from app import llm
from app.errors import AgentFailure
from app.llm import call_model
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
    monkeypatch.setattr(llm, "PROMPT_DIR", tmp_path)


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
```

- [ ] **Step 2: Run it and see it fail.**

Run: `pytest tests/unit/test_llm.py -q`
Expected: `1 error` during collection, with `ImportError: cannot import name 'llm' from 'app'`.

- [ ] **Step 3: Implement.** Create `app/llm.py`:

```python
"""The single choke point for model requests: prompts, timing, usage and the structured-output parse."""

import time
from pathlib import Path

from langchain_core.messages import AIMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from app.errors import AgentFailure
from app.models import MODELS
from app.trace import now_iso

PROMPT_DIR = Path(__file__).parent / "prompts"


def load_prompt(name: str) -> str:
    """The text of app/prompts/<name>.txt."""
    return (PROMPT_DIR / f"{name}.txt").read_text(encoding="utf-8").strip()


def system_message(permitted_label: str, node: str) -> SystemMessage:
    """The system prompt with the permitted label filled in, followed by the node's instruction."""
    system = load_prompt("system").replace("{permitted_label}", permitted_label)
    return SystemMessage(content=f"{system}\n\n{load_prompt(node)}")


def _provider(spec: dict) -> str:
    if spec["provider"] == "openrouter":
        return f"openrouter/{spec['openrouter']['provider_order'][0]}"
    return spec["provider"]


def _usage(raw, spec: dict) -> dict:
    usage = getattr(raw, "usage_metadata", None) or {}
    details = usage.get("output_token_details") or {}
    # Gemini omits the reasoning key when it thought 0 tokens; Ollama never splits thinking out.
    thinking = details.get("reasoning", 0 if spec["provider"] == "google" else None)
    return {
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "thinking_tokens": thinking,
    }


def _cost(meta: dict) -> float:
    return float((meta.get("token_usage") or {}).get("cost") or 0.0)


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
    started, t0 = now_iso(), time.monotonic()
    out = await target.ainvoke([system_message(ctx.permitted_label, node)] + list(messages))
    raw = out["raw"] if isinstance(out, dict) else out
    meta = getattr(raw, "response_metadata", None) or {}
    trace.add_llm_call(
        node=node,
        purpose=purpose,
        ts_start=started,
        latency_s=round(time.monotonic() - t0, 3),
        **_usage(raw, spec),
        cost=_cost(meta),
        provider=_provider(spec),
        model_version=meta.get("model_name") or meta.get("model"),
    )
    if schema is None:
        return out
    if out["parsed"] is None:
        error = out["parsing_error"] or ValueError("the reply held no structured output")
        raise AgentFailure(f"{node}: no parseable {schema.__name__}: {error}")
    return out["parsed"]
```

- [ ] **Step 4: Run it and see it pass.**

Run: `pytest tests/unit/test_llm.py -q`
Expected: `7 passed`.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `pytest tests/unit/test_llm.py -q` prints `7 passed`.

## Phase verification

Run:
```bash
pytest tests/unit/test_trace.py tests/unit/test_models.py tests/unit/test_llm.py -q
python -c "import app.llm, app.models, app.trace, app.errors; print('6a imports ok')"
```
Expected: `19 passed`, then `6a imports ok`.

The architecture's own check for this phase, `pytest tests/unit/test_llm.py -q`, prints `7 passed`.

## API verified

| Library and version | Call | Source checked |
|---|---|---|
| langchain-google-genai 4.5.2 | `ChatGoogleGenerativeAI(model=, thinking_level=, seed=)`; values `minimal`, `low`, `medium`, `high`, `xhigh` | Installed `chat_models.py` (`reasoning_effort` with `alias="thinking_level"`) and `_common.py` (`seed` field). Checked offline with `_prepare_request`: no sampling fields, `thinking_level=MEDIUM`, `seed` |
| langchain-google-genai 4.5.2 | Temperature is set to `None` for Gemini 3+ when not passed | Installed `chat_models.py` `validate_environment` (`_is_gemini_3_or_later`) |
| langchain-google-genai 4.5.2 | `response_metadata["model_name"] = response.model_version`; `usage_metadata` `output_tokens` = candidates + thoughts, with `output_token_details={"reasoning": thoughts}` only when thoughts > 0 | Installed `chat_models.py`, response-parsing and usage blocks |
| langchain-ollama 1.1.0 | `ChatOllama(model=, base_url=, reasoning=True, seed=)`; `_chat_params` sends only non-`None` options and `think=reasoning` | Installed `chat_models.py`; checked offline that `options == {"seed": 123}` and `think is True` |
| langchain-ollama 1.1.0 | `usage_metadata` is `{input_tokens: prompt_eval_count, output_tokens: eval_count}`, with no reasoning split | Installed `chat_models.py` `_get_usage_metadata_from_generation_info` |
| Ollama 0.40.0 | `prompt_eval_count` counts the whole prompt, including cached tokens | `api/types.go` at v0.40.0 (`Metrics.Summary` computes `uncached = PromptEvalCount - cached`) |
| langchain-openai 1.8.5 | `ChatOpenAI(model=, base_url=, api_key=, seed=, extra_body=)`; `temperature` defaults to `None` | Installed `chat_models/base.py` fields; `_get_request_payload` checked offline (`seed` and `extra_body`, no temperature) |
| OpenRouter API | `provider: {order: [...], allow_fallbacks: false}`; `reasoning: {effort}`; sampling names `top_k`, `min_p`, `repetition_penalty` | Context7 `/websites/openrouter_ai`: provider routing, reasoning tokens, parameter list |
| langchain-core 1.8.4 | `BaseChatModel.with_structured_output(schema, include_raw=True)` returns `{"raw", "parsed", "parsing_error"}`, with `parsed=None` on a parse failure | Installed `language_models/chat_models.py`; run in `test_llm.py` |
| langchain-core 1.8.4 | `FakeMessagesListChatModel` (in `langchain_core.language_models.fake_chat_models`), subclassed with `bind_tools` returning `self.bind(...)` | Installed `fake_chat_models.py`; the default `with_structured_output` calls `bind_tools(..., tool_choice="any")` and parses `tool_calls` with `PydanticToolsParser` |
| langchain-core 1.8.4 | `AIMessage.text` is a property that joins the text blocks; `AIMessage.usage_metadata`; `response_metadata` | Run against fake and offline models |

UNVERIFIED:
1. **Whether `gemini-3.5-flash-lite` accepts `seed`.** Phase 2b Task 3 Step 5 checks it live.
   - Fallback: pass `seed=None` for the `google` provider in `load_model`, and have phase 7 record the seed as not sent.
2. **OpenRouter cost in `response_metadata["token_usage"]["cost"]` (Plan C only).** ChatOpenAI passes the raw `usage` dict through, but the presence of `cost` was not observed.
   - Fallback: query OpenRouter's generation endpoint with `response_metadata["id"]` after the run.
3. **The served provider on Plan C.** ChatOpenAI 1.8.5 drops OpenRouter's top-level `provider` response field ("Non-standard response fields ... are not extracted").
   - The per-call `provider` therefore records the pinned slug (`openrouter/<order[0]>`), which is the only provider allowed because fallbacks are disabled.
   - Fallback: OpenRouter's generation endpoint, as in item 2.
4. **Gemini 3 tool calling through OpenRouter with ChatOpenAI.** OpenRouter documents that `reasoning_details` must be passed back during tool use, and ChatOpenAI does not preserve them.
   - Fallback if Plan C is triggered for Gemini: the provider-specific `ChatOpenRouter` from `langchain-openrouter`, after the team approves the change.
