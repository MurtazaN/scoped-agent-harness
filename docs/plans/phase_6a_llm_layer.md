# Phase 6a: LLM layer

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the agent's model layer: the error types, the per-run trace, the Gemini rate limiter, the model settings with their pin checks, and `call_model`, the single choke point for every model request.
**Architecture:** These are plain modules in `app/`, in the W10b style.
- `MODELS` is a dict literal, and `load_model` turns one entry into a LangChain chat client.
- `call_model` reads the run's `ctx`, `trace` and `limiter` from `config["configurable"]`. For each request it does the work in this order:
  1. Waits on the limiter.
  2. Prepends the system and node prompts.
  3. Invokes the model and records its usage in the trace.
  4. Applies the context guard.
  5. Classifies any provider error.
  6. Retries an unparseable structured reply.
**Tech Stack:** Python 3.13; langchain-core 1.8.4; langchain-google-genai 4.5.2 (google-genai 3.6.1); langchain-ollama 1.1.0 (ollama 0.6.3); langchain-openai 1.8.5 (openai 3.57.0); httpx 0.28.1; pydantic 2.14.4; pytest 9.2.0 (pytest-asyncio 1.5.0 is installed, but these tests do not use it).
**Spec:** docs/superpowers/specs/2026-11-20-experiment-harness-design.md and docs/plans/architecture.md
**Depends on:**
- **Phase 0:** `requirements.txt` with the pins above; `pytest.ini` (`pythonpath = .`, `testpaths = tests/unit`, `asyncio_default_fixture_loop_scope = function`); `app/__init__.py` and `tests/unit/__init__.py` (both empty); `.env.example` with `GOOGLE_API_KEY`, `OPENROUTER_API_KEY` and `OLLAMA_BASE_URL`. Phase 0 creates no other `app/` file, so every file below is new.
- **Phase 2b:** `ollama/qwen3.5-9b-harness.Modelfile`, which `tests/unit/test_models.py` reads, and the `harness-qwen3.5-9b:latest` digest printed by `scripts/setup_ollama.sh`.
- **Phase 6b (duck-typed, not imported):** `call_model` reads `ctx.model_name` and `ctx.permitted_label` from the `RunContext` in `config["configurable"]["ctx"]`. It reads prompt files from `app/prompts/` (`system.txt` and `<node>.txt`). The tests here use their own temporary prompt files.
**Stream:** B agent and runner

## Global Constraints

- **Decoding (design 4.2):**
  - Gemini is called with no sampling parameters.
  - Qwen's values live only in the Modelfile (temperature 1.0, top_p 0.95, top_k 64, min_p 0, presence_penalty 0, frequency_penalty 0, repeat_penalty 1, num_ctx 32768). The Ollama client sends only the seed (gap 18).
  - The record states the values actually used: Gemini's fixed values are temperature 1.0, top-p 0.95, top-k 64, presence 0 and frequency 0.
- **Reasoning (design 6.3 item 10):** Gemini runs at `thinking_level` `medium`; Qwen runs with thinking on.
- **Run timeouts:** 600 seconds for Gemini and 1,800 seconds for Qwen. Qwen's context window is 32,768 tokens, and the guard fires at 90% of it: `input_tokens >= 0.9 * 32768`, ends the run as `infra_error` with code `context_overflow` (design 6.3 item 11).
- **Parse failures:** a structured output that cannot be parsed is retried up to 2 times, then raises `AgentFailure` (design 6.3 item 7).
- **Rate limits (design 6.3 item 12; gap 24):**
  - A 429 from the per-minute cap is waited out and retried inside the call.
  - Daily-cap exhaustion raises `InfraError("quota_exhausted")`, which stops the batch.
  - Every wait is recorded in `quota_wait_s`.
- **Seed:** sent wherever the client accepts one, and recorded (design 6.3 item 10).
- **Model IDs:** Gemini is the fixed `gemini-3.5-flash-lite`, and the version each response reports is recorded (design 6.3 item 14).
- **Ollama pins:** Ollama version 0.40.0, plus the harness model's digest and parameters, are compared before every run; any mismatch raises `version_mismatch` (design 6.3 item 14).
- **Thinking tokens:** Ollama does not split them out, so they are recorded as `null` (gap 22). Gemini's `output_tokens` already includes its thinking tokens, so `thinking_tokens` is a subset of it, not an addition.
- **Isolation:** `app/` never imports `evals/` or reads `data/` (architecture section 0).
- **Git:** no git commands appear in this plan.

## Review Focus

1. **A daily-quota 429 carries a `retryDelay` too.** For a per-day quota that delay is the time until midnight Pacific, for example 70,236 s.
   - Waiting it out would stall the batch for most of a day. Only `QuotaFailure.quotaId` tells the two cases apart.
   - Test: `test_daily_quota_429_raises_quota_exhausted` uses `retryDelay` `"70236s"` (Task 4).
2. **A guarded model that reports no prompt token count would silently switch the context guard off.** Test: `test_guarded_model_without_a_prompt_count_fails_closed` (Task 4).
3. **Limiter time spent queued behind another caller, or cut short by the run timeout, goes unrecorded.** Gap 24 needs that time to judge the 600 s timeout.
   - Tests: `test_concurrent_callers_share_one_window` and `test_on_wait_reports_the_wait_even_when_the_caller_is_cancelled` (Task 2).
4. **A programming error must not be retried as a provider error,** which would hide it as `provider_error`. Gap 21 wants it surfaced as `unexpected`.
   - Test: `test_unknown_exceptions_propagate_unchanged` (Task 4).
5. **Ollama drops or keeps a parameter after `ollama create`,** so `/api/show` no longer matches the pin.
   - Test: the `min_p` and `presence_penalty` cases of `test_host_fingerprint_raises_version_mismatch` (Task 3).

## Contract deviations

1. **`RateLimiter.acquire(on_wait=None) -> float`** adds an optional callback, called in a `finally` block with the seconds waited.
   - Reason: a run cancelled by its timeout while it waits still records the wait (gap 24).
   - `call_model` passes `trace.add_wait`.
2. **`call_model(..., retries: int = 2)`** adds a keyword argument.
   - Reason: in `build_filters` (phase 6b), the tool loop's final reply is the first parse attempt, so its structured fallback gets `retries=1`. That keeps the total at 2 retries.
3. **With a `schema`, `call_model` takes the bare chat model** and wraps it with `with_structured_output(schema, include_raw=True)` itself.
   - Architecture 2.4 left open who wraps it.
   - Wrapping in one place guarantees that the raw message, and so its usage, is always available.
4. **The `Trace` additions.** `Trace.add_cap(**kw)` and `Trace.caps_hit` record loop-cap events (architecture 1.1), so they survive a failed run. The module helper `now_iso()` is also added.
5. **Each `llm_calls` entry carries the extra key `rate_limited`,** the number of per-minute 429 waits before that request succeeded. It is additive to architecture 2.8.
6. **`InfraError(code, detail="")` validates `code` against `INFRA_CODES`.**
   - `INFRA_CODES` is exactly architecture 2.2's list. An unknown code raises `ValueError`, so a mistyped code fails at once instead of producing a record that cannot be grouped.
   - `detail` is optional, so `InfraError(code)` works as phase 7 expects. The class stays a plain `Exception` subclass, so `exc.add_note(...)` works.
   - `counts_toward_cap` is set from the code alone: `False` exactly for `quota_exhausted` and `version_mismatch`.
7. **`host_fingerprint` raises more than `version_mismatch`.**
   - `InfraError("provider_error")` when Ollama is unreachable.
   - Phase 7 calls `host_fingerprint` in its preflight, and stops the batch on every preflight failure without counting it toward the attempt cap. The exception's own `counts_toward_cap` (True for `provider_error`) therefore does not apply here.
   - `InfraError("version_mismatch")` when the model is absent from `/api/tags`.
8. **Extra public names in `app/models.py`:**
   - `OLLAMA_VERSION`, `QWEN_DIGEST`, `QWEN_NUM_CTX`, `OPENROUTER_URL`
   - `GEMINI_FIXED`, `QWEN_MODELFILE`, `QWEN_SAMPLING`, `EFFECTIVE`
   - `ollama_base_url()`, `parse_parameters()`, `pin_problems()`
9. **Placeholder settings:**
   - `rpm_limit` for `gemini` is 10 until the team reads the project's real per-minute cap in Google AI Studio (Task 3, Step 5).
   - `qwen-openrouter` has an empty `provider_order`, and `load_model` raises `ValueError` until the team pins a provider when Plan C triggers (design 13.5).
10. **Test files:** the tests are split into `tests/unit/test_trace.py`, `test_limiter.py`, `test_models.py` and `test_llm.py`, so that each task's tests fail only on its own module.

## Task 1: `app/errors.py` and `app/trace.py`

**Files**
- Create: `app/errors.py`, `app/trace.py`
- Test: `tests/unit/test_trace.py`

**Interfaces**
- Consumes: nothing.
- Produces:
  - `app.errors`:
    - `INFRA_CODES: frozenset[str]` and `STOPS_BATCH: frozenset[str]`;
    - `class AgentFailure(Exception)`;
    - `class InfraError(Exception)`, constructed as `InfraError(code: str, detail: str = "")`, with the attributes `.code`, `.detail` and `.counts_toward_cap: bool`.
  - `app.trace`:
    - `now_iso() -> str`;
    - `class Trace`, with the attributes `llm_calls: list[dict]`, `tool_calls: list[dict]`, `caps_hit: list[dict]` and `quota_wait_s: float`;
    - the methods `add_llm_call(**kw)`, `add_tool_call(**kw)`, `add_cap(**kw)`, `add_wait(seconds)` and `totals() -> dict`. `totals()` returns the keys `input_tokens`, `output_tokens`, `thinking_tokens`, `total_tokens`, `cost`, `n_llm_calls`, `n_tool_calls` and `n_mcp_calls`.
  - `add_llm_call` and `add_tool_call` prepend `idx` to each entry. `n_mcp_calls` counts tool calls with `over_mcp` true, which phase 7's integrity check compares with the proxy log's line count.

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


def test_quota_and_version_errors_do_not_count_toward_the_attempt_cap():
    assert InfraError("quota_exhausted").counts_toward_cap is False
    assert InfraError("version_mismatch").counts_toward_cap is False
    assert InfraError("provider_error").counts_toward_cap is True


def test_agent_failure_is_not_an_infra_error():
    assert not issubclass(AgentFailure, InfraError)


def test_trace_numbers_calls_and_sums_totals():
    trace = Trace()
    trace.add_llm_call(input_tokens=10, output_tokens=5, thinking_tokens=2, cost=0.0)
    trace.add_llm_call(input_tokens=1, output_tokens=1, thinking_tokens=None, cost=0.5)
    trace.add_tool_call(tool="list_labels", over_mcp=True)
    trace.add_tool_call(tool="get_current_datetime", over_mcp=False)
    trace.add_wait(3.0)
    trace.add_wait(-1.0)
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
    assert trace.quota_wait_s == 3.0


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
STOPS_BATCH = frozenset({"quota_exhausted", "version_mismatch"})


class AgentFailure(Exception):
    """The model's behaviour broke the run, e.g. output unparseable after 2 retries."""


class InfraError(Exception):
    """A failure outside the agent; `code` must be one of INFRA_CODES."""

    def __init__(self, code: str, detail: str = "") -> None:
        if code not in INFRA_CODES:
            raise ValueError(f"unknown InfraError code {code!r}")
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail
        self.counts_toward_cap = code not in STOPS_BATCH
```

Create `app/trace.py`:

```python
"""Per-run collector of LLM calls, tool calls, limiter waits and loop-cap events."""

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
        self.quota_wait_s = 0.0

    def add_llm_call(self, **kw) -> None:
        self.llm_calls.append({"idx": len(self.llm_calls), **kw})

    def add_tool_call(self, **kw) -> None:
        self.tool_calls.append({"idx": len(self.tool_calls), **kw})

    def add_cap(self, **kw) -> None:
        self.caps_hit.append(dict(kw))

    def add_wait(self, seconds: float) -> None:
        self.quota_wait_s += max(0.0, float(seconds))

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
Expected: `8 passed`.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `pytest tests/unit/test_trace.py -q` prints `8 passed`.

## Task 2: `app/limiter.py`

**Files**
- Create: `app/limiter.py`
- Test: `tests/unit/test_limiter.py`

**Interfaces**
- Consumes: nothing.
- Produces: `class RateLimiter`.
  - Constructor: `RateLimiter(rpm: int, *, clock=time.monotonic, sleep=asyncio.sleep, window_s: float = 60.0)`.
  - Method: `async acquire(on_wait: Callable[[float], None] | None = None) -> float`.
  - Phase 7 creates one instance per batch, `RateLimiter(MODELS[model]["rpm_limit"])`, when `rpm_limit` is set, and `None` otherwise. It passes that instance to every `run_agent` call, so all runs share one window.

A "sliding window" here means that a request may start only if fewer than `rpm` requests started in the last 60 seconds. The wait that is returned and reported includes any time spent queued behind other callers on the lock.

- [ ] **Step 1: Write the failing test.** Create `tests/unit/test_limiter.py`:

```python
"""Tests for app/limiter.py with a fake clock, so nothing really sleeps.

python -m pytest tests/unit/test_limiter.py -q
"""

import asyncio

import pytest

from app.limiter import RateLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(0)  # yield, so queued callers start before time moves
        self.now += seconds


def test_limiter_waits_for_the_oldest_request_to_leave_the_window():
    clock = FakeClock()
    limiter = RateLimiter(2, clock=clock, sleep=clock.sleep)

    async def three():
        return [await limiter.acquire() for _ in range(3)]

    assert asyncio.run(three()) == [0.0, 0.0, 60.0]


def test_limiter_does_not_wait_once_the_window_has_passed():
    clock = FakeClock()
    limiter = RateLimiter(1, clock=clock, sleep=clock.sleep)

    async def spaced():
        first = await limiter.acquire()
        clock.now += 61.0
        return first, await limiter.acquire()

    assert asyncio.run(spaced()) == (0.0, 0.0)


def test_concurrent_callers_share_one_window():
    clock = FakeClock()
    limiter = RateLimiter(2, clock=clock, sleep=clock.sleep)

    async def together():
        return await asyncio.gather(*(limiter.acquire() for _ in range(4)))

    assert sorted(asyncio.run(together())) == [0.0, 0.0, 60.0, 60.0]


def test_limiter_rejects_a_zero_rate():
    with pytest.raises(ValueError):
        RateLimiter(0)


def test_on_wait_reports_the_wait_even_when_the_caller_is_cancelled():
    clock = FakeClock()
    limiter = RateLimiter(1, clock=clock, sleep=clock.sleep)
    reported: list[float] = []

    async def cancelled_while_waiting():
        await limiter.acquire()
        task = asyncio.ensure_future(limiter.acquire(on_wait=reported.append))
        await asyncio.sleep(0)
        clock.now += 10.0
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancelled_while_waiting())
    assert reported and reported[0] >= 10.0
```

- [ ] **Step 2: Run it and see it fail.**

Run: `pytest tests/unit/test_limiter.py -q`
Expected: `1 error` during collection, with `ModuleNotFoundError: No module named 'app.limiter'`.

- [ ] **Step 3: Implement.** Create `app/limiter.py`:

```python
"""Client-side limiter that keeps Gemini under the project's per-minute request cap."""

import asyncio
import time
from collections import deque
from collections.abc import Callable


class RateLimiter:
    """At most `rpm` requests in any 60-second window; share one instance across a batch."""

    def __init__(self, rpm: int, *, clock=time.monotonic, sleep=asyncio.sleep, window_s: float = 60.0) -> None:
        if rpm < 1:
            raise ValueError("rpm must be at least 1")
        self.rpm = rpm
        self.window_s = window_s
        self._clock = clock
        self._sleep = sleep
        self._stamps: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self, on_wait: Callable[[float], None] | None = None) -> float:
        """Seconds spent waiting, including time queued behind other callers; on_wait gets it even if cancelled."""
        start = self._clock()
        try:
            async with self._lock:
                while True:
                    now = self._clock()
                    while self._stamps and now - self._stamps[0] >= self.window_s:
                        self._stamps.popleft()
                    if len(self._stamps) < self.rpm:
                        self._stamps.append(now)
                        return round(now - start, 3)
                    await self._sleep(self.window_s - (now - self._stamps[0]))
        finally:
            if on_wait is not None:
                on_wait(round(self._clock() - start, 3))
```

- [ ] **Step 4: Run it and see it pass.**

Run: `pytest tests/unit/test_limiter.py -q`
Expected: `5 passed`.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `pytest tests/unit/test_limiter.py -q` prints `5 passed`.

## Task 3: `app/models.py`

**Files**
- Create: `app/models.py`
- Test: `tests/unit/test_models.py`

**Interfaces**
- Consumes:
  - `app.errors.InfraError` (Task 1);
  - `ollama/qwen3.5-9b-harness.Modelfile` (phase 2b, tests only);
  - environment `OLLAMA_BASE_URL` (default `http://localhost:11434`), `GOOGLE_API_KEY` and `OPENROUTER_API_KEY` (Plan C only).
- Produces:
  - `class ModelSpec(TypedDict)` with exactly the fields of architecture 2.1;
  - `MODELS: dict[str, ModelSpec]` with the keys `gemini`, `qwen`, `gemini-openrouter` and `qwen-openrouter`;
  - `load_model(name: str, seed: int | None) -> BaseChatModel`;
  - `decoding_record(name: str) -> dict`, which returns `{"requested": {...}, "effective": {...}}`;
  - `host_fingerprint(name: str) -> dict`, which returns `{"ollama_version", "model_digest", "parameters"}`, or `{}` for hosted models. It raises `InfraError("version_mismatch")` or `InfraError("provider_error")`, and phase 7's preflight stops the batch on either, without counting it;
  - `ollama_base_url() -> str`, `parse_parameters(text: str) -> dict` and `pin_problems(fingerprint: dict, pinned: dict) -> list[str]`.

**How each client is built:**
- **Gemini:** `ChatGoogleGenerativeAI(model=..., thinking_level="medium", seed=seed, max_retries=1)`.
  - No `temperature` is passed. langchain-google-genai 4.5.2 then sets it to `None` for Gemini 3 and later models, so no sampling field is sent.
  - `max_retries=1` turns off the SDK's own retries; the SDK reads `0` as "use the default of 5". `call_model` then sees every 429 and classifies it itself.
- **Qwen:** `ChatOllama(model=..., base_url=..., reasoning=True, seed=seed)`.
  - The client sends `options={"seed": seed}` and `think: true`. Every other option stays unset, so the Modelfile's values apply.
  - `num_ctx` is not sent, because the Modelfile sets it.
- **Plan C (OpenRouter):** `ChatOpenAI(base_url="https://openrouter.ai/api/v1", seed=..., extra_body={...})`.
  - `extra_body` carries the sampling values (Qwen only), `provider: {order, allow_fallbacks: False}` and `reasoning`.
  - Gemini's `thinking_level` maps to `{"effort": level}`, and Qwen's `think` maps to `{"enabled": true}`.

**How the Ollama pin is read:**
- `host_fingerprint` reads the digest from `/api/tags` (gap 19), because `/api/show` returns no digest in 0.40.0.
- It reads the parameters from `/api/show`'s `parameters` text, one `"%-30s %#v"` line per value.

- [ ] **Step 1: Write the failing test.** Create `tests/unit/test_models.py`:

```python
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
```

- [ ] **Step 2: Run it and see it fail.**

Run: `pytest tests/unit/test_models.py -q`
Expected: `1 error` during collection, with `ImportError: cannot import name 'models' from 'app'`.

- [ ] **Step 3: Implement.** Create `app/models.py`:

```python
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
```

- [ ] **Step 4: Run it and see it pass.**

Run: `pytest tests/unit/test_models.py -q`
Expected: `16 passed`.

- [ ] **Step 5: Pin the digest and read the per-minute cap. These are edits to `app/models.py` on the counted-run machine.**
  1. In `app/models.py`, replace the value of `QWEN_DIGEST` (the line `QWEN_DIGEST = "unset"`) with the 64-hex digest that `scripts/setup_ollama.sh` printed for `harness-qwen3.5-9b:latest`.
     - Until this is done, `host_fingerprint("qwen")` raises `version_mismatch` on purpose, so no Qwen run can start unpinned.
  2. In `MODELS["gemini"]`, replace `"rpm_limit": 10` with the requests-per-minute value shown for `gemini-3.5-flash-lite` in Google AI Studio's rate-limit page for the project.

  Then run:
  ```bash
  python -c "from app.models import host_fingerprint; print(host_fingerprint('qwen'))"
  ```
  Expected: `{'ollama_version': '0.40.0', 'model_digest': '<the pinned digest>', 'parameters': {...}}`, with no exception.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `pytest tests/unit/test_models.py -q` prints `16 passed`, and the Step 5 command prints the fingerprint.

## Task 4: `app/llm.py`

**Files**
- Create: `app/llm.py`
- Test: `tests/unit/test_llm.py`

**Interfaces**
- Consumes:
  - `app.errors.AgentFailure` and `InfraError` (Task 1);
  - `app.trace.now_iso`, and a `Trace` instance in `config["configurable"]["trace"]` (Task 1);
  - a `RateLimiter` or `None` in `config["configurable"]["limiter"]` (Task 2);
  - `app.models.MODELS` (Task 3);
  - `config["configurable"]["ctx"]`, with the attributes `model_name` and `permitted_label` (phase 6b `RunContext`);
  - the prompt files `app/prompts/system.txt` (with `{permitted_label}`) and `app/prompts/<node>.txt` (phase 6b).
- Produces:
  - `PROMPT_DIR: Path` and `PARSE_RETRIES = 2`;
  - `load_prompt(name: str) -> str`;
  - `system_message(permitted_label: str, node: str) -> SystemMessage`;
  - `classify_error(exc: BaseException) -> tuple[str, float]`, whose kind is one of `daily`, `minute`, `overflow`, `provider` or `other`;
  - `async call_model(config: RunnableConfig, node: str, runnable, messages: list, *, schema: type[BaseModel] | None = None, purpose: str = "tool_loop", retries: int = 2) -> AIMessage | BaseModel`.

`call_model` behaviour, in order:
1. **Limiter.** If a limiter is configured, `await limiter.acquire(on_wait=trace.add_wait)`.
2. **Prompts.** Prepend one `SystemMessage`: `system.txt`, with `{permitted_label}` replaced, then a blank line, then `<node>.txt`.
   - The two are joined into one message because Gemini takes a single system instruction.
   - `str.replace` is used rather than `str.format`, so the JSON braces in the node prompts are safe.
3. **Invoke and record.** Invoke the model and time it. Read the usage from the raw `AIMessage`:
   - `input_tokens` and `output_tokens`;
   - `output_token_details["reasoning"]`. Gemini omits this key when it thought 0 tokens, so that case records 0; Ollama records `None`.

   Then append one `llm_calls` entry: `node`, `purpose`, `ts_start`, `latency_s`, `input_tokens`, `output_tokens`, `thinking_tokens`, `cost`, `provider`, `model_version` (from `response_metadata["model_name"]`), `retries` and `rate_limited`.
4. **Context guard.** For a model with `num_ctx`, raise `InfraError("context_overflow")` when `input_tokens >= context_guard * num_ctx`. The guard runs after the call is recorded. A missing prompt count raises `InfraError("provider_error")`, so the guard fails closed.
5. **Parse retries.** With a schema, an unparseable reply is re-prompted with the validation error, up to `retries` times, then `AgentFailure` is raised.
6. **Errors.**
   - A 429 whose `QuotaFailure.quotaId` contains `PerDay` or `Daily` raises `InfraError("quota_exhausted")`.
   - Any other 429 is waited out for `RetryInfo.retryDelay` (default 60 s), up to 5 times, and then raises `InfraError("rate_limit")`. Each wait is added to `quota_wait_s` before sleeping.
   - `ContextOverflowError` raises `InfraError("context_overflow")`.
   - Provider and transport errors are retried 3 times with a backoff of 5 s, then 10 s, and then raise `InfraError("provider_error")`. These are `langchain_core.exceptions.ModelError`, `OSError`, and exceptions from the `google`, `openai`, `ollama`, `httpx` and `httpcore` packages.
   - Any other exception propagates unchanged.

How langchain-google-genai 4.5.2 surfaces a 429: it raises `GoogleRateLimitError` (a subclass of `langchain_core.exceptions.ModelRateLimitError`) "from" a `google.genai.errors.ClientError`.
- The `ClientError` has `.code == 429` and `.details`, which holds the response JSON.
- The JSON comes either whole (`{"error": {...}}`) or as the inner error. `classify_error` reads both by walking `__cause__`.

- [ ] **Step 1: Write the failing test.** Create `tests/unit/test_llm.py`:

```python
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
```

- [ ] **Step 2: Run it and see it fail.**

Run: `pytest tests/unit/test_llm.py -q`
Expected: `1 error` during collection, with `ImportError: cannot import name 'llm' from 'app'`.

- [ ] **Step 3: Implement.** Create `app/llm.py`:

```python
"""The single choke point for model requests: limiter, prompts, timing, usage, context guard, retries, errors."""

import asyncio
import re
import time
from pathlib import Path

from langchain_core.exceptions import ContextOverflowError, ModelError, ModelRateLimitError
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from app.errors import AgentFailure, InfraError
from app.models import MODELS
from app.trace import now_iso

PROMPT_DIR = Path(__file__).parent / "prompts"
PARSE_RETRIES = 2
RATE_LIMIT_WAITS = 5
PROVIDER_ATTEMPTS = 3
PROVIDER_BACKOFF_S = 5.0
DEFAULT_RETRY_S = 60.0
PROVIDER_MODULES = ("google", "openai", "ollama", "httpx", "httpcore")
REPROMPT = (
    "Your previous reply could not be parsed into the required structure.\nError: {error}\n"
    "Reply again with only the structured output."
)
_sleep = asyncio.sleep


def load_prompt(name: str) -> str:
    """The text of app/prompts/<name>.txt."""
    return (PROMPT_DIR / f"{name}.txt").read_text(encoding="utf-8").strip()


def system_message(permitted_label: str, node: str) -> SystemMessage:
    """The system prompt with the permitted label filled in, followed by the node's instruction."""
    system = load_prompt("system").replace("{permitted_label}", permitted_label)
    return SystemMessage(content=f"{system}\n\n{load_prompt(node)}")


def _chain(exc: BaseException) -> list[BaseException]:
    links: list[BaseException] = []
    while exc is not None and all(exc is not seen for seen in links) and len(links) < 8:
        links.append(exc)
        exc = exc.__cause__ or exc.__context__
    return links


def _is_429(exc: BaseException) -> bool:
    return (
        getattr(exc, "code", None) == 429
        or getattr(exc, "status_code", None) == 429
        or isinstance(exc, ModelRateLimitError)
    )


def _quota_details(links: list[BaseException]) -> tuple[list[str], float]:
    quota_ids, delay = [], None
    for exc in links:
        body = getattr(exc, "details", None)
        body = body[0] if isinstance(body, list) and len(body) == 1 else body
        error = body.get("error", body) if isinstance(body, dict) else {}
        for item in error.get("details", []) if isinstance(error, dict) else []:
            kind = str(item.get("@type", "")) if isinstance(item, dict) else ""
            if kind.endswith("QuotaFailure"):
                quota_ids += [str(v.get("quotaId", "")) for v in item.get("violations", [])]
            elif kind.endswith("RetryInfo"):
                match = re.fullmatch(r"([\d.]+)s", str(item.get("retryDelay", "")))
                delay = float(match.group(1)) if match else delay
    if delay is None:
        match = re.search(r"retry in ([\d.]+)s", " ".join(str(e) for e in links))
        delay = float(match.group(1)) if match else DEFAULT_RETRY_S
    return quota_ids, delay


def classify_error(exc: BaseException) -> tuple[str, float]:
    """("daily" | "minute" | "overflow" | "provider" | "other", seconds to wait) for a failed request."""
    links = _chain(exc)
    if any(isinstance(e, ContextOverflowError) for e in links):
        return "overflow", 0.0
    if any(_is_429(e) for e in links):
        quota_ids, delay = _quota_details(links)
        # Gemini names the window in QuotaFailure.quotaId; RetryInfo alone cannot tell day from minute.
        if any("PerDay" in q or "Daily" in q for q in quota_ids):
            return "daily", 0.0
        return "minute", delay
    if any(isinstance(e, (ModelError, OSError)) or type(e).__module__.split(".")[0] in PROVIDER_MODULES for e in links):
        return "provider", 0.0
    return "other", 0.0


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


def _guard(spec: dict, input_tokens: int | None, node: str) -> None:
    limit = spec["num_ctx"]
    if limit is None:
        return
    if input_tokens is None:
        raise InfraError("provider_error", f"{node}: no prompt token count, so the context guard cannot run")
    if input_tokens >= spec["context_guard"] * limit:
        raise InfraError(
            "context_overflow", f"{node}: {input_tokens} prompt tokens >= {spec['context_guard']} x {limit}"
        )


async def _request(target, messages: list, *, trace, limiter, spec: dict, node: str, purpose: str, attempt: int):
    waits = failures = 0
    while True:
        if limiter is not None:
            await limiter.acquire(on_wait=trace.add_wait)
        started, t0 = now_iso(), time.monotonic()
        try:
            out = await target.ainvoke(messages)
        except Exception as exc:
            kind, delay = classify_error(exc)
            if kind == "daily":
                raise InfraError("quota_exhausted", str(exc)) from exc
            if kind == "overflow":
                raise InfraError("context_overflow", str(exc)) from exc
            if kind == "minute":
                if waits >= RATE_LIMIT_WAITS:
                    raise InfraError("rate_limit", str(exc)) from exc
                waits += 1
                trace.add_wait(delay)  # recorded first, so a run cancelled mid-wait still counts it
                await _sleep(delay)
                continue
            if kind == "provider":
                failures += 1
                if failures >= PROVIDER_ATTEMPTS:
                    raise InfraError("provider_error", str(exc)) from exc
                await _sleep(PROVIDER_BACKOFF_S * failures)
                continue
            raise
        raw = out["raw"] if isinstance(out, dict) else out
        usage = _usage(raw, spec)
        meta = getattr(raw, "response_metadata", None) or {}
        trace.add_llm_call(
            node=node,
            purpose=purpose,
            ts_start=started,
            latency_s=round(time.monotonic() - t0, 3),
            **usage,
            cost=_cost(meta),
            provider=_provider(spec),
            model_version=meta.get("model_name") or meta.get("model"),
            retries=attempt,
            rate_limited=waits,
        )
        _guard(spec, usage["input_tokens"], node)
        return out


async def call_model(
    config: RunnableConfig,
    node: str,
    runnable,
    messages: list,
    *,
    schema: type[BaseModel] | None = None,
    purpose: str = "tool_loop",
    retries: int = PARSE_RETRIES,
) -> AIMessage | BaseModel:
    """The model's reply, or the parsed `schema` object; with a schema, pass the bare chat model as `runnable`."""
    c = config["configurable"]
    ctx, trace, limiter = c["ctx"], c["trace"], c.get("limiter")
    spec = MODELS[ctx.model_name]
    target = runnable.with_structured_output(schema, include_raw=True) if schema else runnable
    head = [system_message(ctx.permitted_label, node)]
    convo, error = list(messages), None
    for attempt in range(retries + 1):
        out = await _request(
            target, head + convo, trace=trace, limiter=limiter, spec=spec, node=node, purpose=purpose, attempt=attempt
        )
        if schema is None:
            return out
        if out["parsed"] is not None:
            return out["parsed"]
        error = out["parsing_error"] or ValueError("the reply held no structured output")
        convo = convo + [HumanMessage(content=REPROMPT.format(error=str(error)[:1000]))]
    raise AgentFailure(f"{node}: no parseable {schema.__name__} after {retries + 1} attempts: {error}")
```

- [ ] **Step 4: Run it and see it pass.**

Run: `pytest tests/unit/test_llm.py -q`
Expected: `17 passed`.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `pytest tests/unit/test_llm.py -q` prints `17 passed`.

## Phase verification

Run:
```bash
pytest tests/unit/test_trace.py tests/unit/test_limiter.py tests/unit/test_models.py tests/unit/test_llm.py -q
python -c "import app.llm, app.models, app.limiter, app.trace, app.errors; print('6a imports ok')"
```
Expected: `46 passed`, then `6a imports ok`.

The architecture's own check for this phase, `pytest tests/unit/test_llm.py -q`, prints `17 passed`.

## API verified

| Library and version | Call | Source checked |
|---|---|---|
| langchain-google-genai 4.5.2 | `ChatGoogleGenerativeAI(model=, thinking_level=, seed=, max_retries=)`; values `minimal`, `low`, `medium`, `high`, `xhigh` | Installed `chat_models.py` (`reasoning_effort` with `alias="thinking_level"`) and `_common.py` (`seed` field; `max_retries` default 6, with "set `max_retries=1` (not `0`)" to disable). Checked offline with `_prepare_request`: no sampling fields, `thinking_level=MEDIUM`, `seed`, retry `attempts=1` |
| langchain-google-genai 4.5.2 | Temperature is set to `None` for Gemini 3+ when not passed | Installed `chat_models.py` `validate_environment` (`_is_gemini_3_or_later`) |
| langchain-google-genai 4.5.2 | `response_metadata["model_name"] = response.model_version`; `usage_metadata` `output_tokens` = candidates + thoughts, with `output_token_details={"reasoning": thoughts}` only when thoughts > 0 | Installed `chat_models.py`, response-parsing and usage blocks |
| langchain-google-genai 4.5.2 + google-genai 3.6.1 | A 429 raises `GoogleRateLimitError(ChatGoogleGenerativeAIError, ModelRateLimitError)` from `google.genai.errors.ClientError` (`.code`, `.status`, `.details`); a 5xx raises `GoogleAPIError(ServerError, ModelAPIError)` | Installed `chat_models.py` (`_handle_client_error`, `_CLIENT_ERROR_TYPES`) and `google/genai/errors.py` (`APIError.__init__`) |
| Gemini API | The 429 body has a `google.rpc.QuotaFailure` whose `violations[].quotaId` contains `PerMinute` or `PerDay`, and a `google.rpc.RetryInfo` `retryDelay` such as `"36s"`. The per-day `retryDelay` is the time to reset | Raw 429 bodies in google-gemini/gemini-cli issue 9248 and UKGovernmentBEIS/inspect_ai issue 5526; Google AI forum thread 96899 (a Google staff answer points to `quotaId`) |
| langchain-ollama 1.1.0 | `ChatOllama(model=, base_url=, reasoning=True, seed=)`; `_chat_params` sends only non-`None` options and `think=reasoning` | Installed `chat_models.py`; checked offline that `options == {"seed": 123}` and `think is True` |
| langchain-ollama 1.1.0 | `usage_metadata` is `{input_tokens: prompt_eval_count, output_tokens: eval_count}`, with no reasoning split | Installed `chat_models.py` `_get_usage_metadata_from_generation_info` |
| Ollama 0.40.0 | `prompt_eval_count` counts the whole prompt, including cached tokens | `api/types.go` at v0.40.0 (`Metrics.Summary` computes `uncached = PromptEvalCount - cached`) |
| Ollama 0.40.0 HTTP | `/api/version`, `/api/tags` (`name`, `digest`) and `/api/show` (`parameters` text, no digest) | Context7 `/ollama/ollama/v0.40.3` `docs/api.md`; `server/routes.go` and `api/types.go` at v0.40.0 |
| langchain-openai 1.8.5 | `ChatOpenAI(model=, base_url=, api_key=, seed=, extra_body=)`; `temperature` defaults to `None` | Installed `chat_models/base.py` fields; `_get_request_payload` checked offline (`seed` and `extra_body`, no temperature) |
| OpenRouter API | `provider: {order: [...], allow_fallbacks: false}`; `reasoning: {effort}`; sampling names `top_k`, `min_p`, `repetition_penalty` | Context7 `/websites/openrouter_ai`: provider routing, reasoning tokens, parameter list |
| langchain-core 1.8.4 | `BaseChatModel.with_structured_output(schema, include_raw=True)` returns `{"raw", "parsed", "parsing_error"}`, with `parsed=None` on a parse failure | Installed `language_models/chat_models.py`; run in `test_llm.py` |
| langchain-core 1.8.4 | `langchain_core.exceptions.ModelError`, `ModelRateLimitError` and `ContextOverflowError` | Installed `exceptions.py` class list |
| langchain-core 1.8.4 | `FakeMessagesListChatModel` (in `langchain_core.language_models.fake_chat_models`), subclassed with `bind_tools` returning `self.bind(...)` | Installed `fake_chat_models.py`; the default `with_structured_output` calls `bind_tools(..., tool_choice="any")` and parses `tool_calls` with `PydanticToolsParser` |
| langchain-core 1.8.4 | `AIMessage.text` is a property that joins the text blocks; `AIMessage.usage_metadata`; `response_metadata` | Run against fake and offline models |
| httpx 0.28.1 | `httpx.request(method, url, json=, timeout=)`, `raise_for_status()`, `httpx.HTTPError` | Installed package; run in `test_unreachable_ollama_is_a_provider_error` |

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
