# Phase 7: Runner, run records and resume

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run the agent on every model, task, trial and condition in a fixed interleaved order, and write one complete, flushed record per attempt, so that a crashed or quota-stopped batch resumes without losing or repeating a run.
**Architecture:** `evals/records.py` holds the JSONL and proxy-log I/O and imports no LangChain, so scoring (phase 8) and judging (phase 9) reuse it. `evals/runner.py` plans the run keys, runs a preflight against the proxy's `/harness/info` and the model host, calls `app.agent.run_agent` under `asyncio.wait_for`, maps every outcome to one of three statuses, copies and hashes the proxy log, checks the integrity counts and appends the record. `run_eval.py` is the W10b-style argparse front end.
**Tech Stack:** Python 3.13; httpx 0.28.1; python-dotenv 1.2.4; pytest 9.2.0 (pytest-asyncio 1.5.0 is installed by phase 0 but these tests call `asyncio.run` and need no plugin); the `app/` modules of phases 6a and 6b, built on langgraph 1.2.20, langchain-mcp-adapters 0.3.2, mcp 1.30.0 and Ollama 0.40.0.
**Spec:** docs/superpowers/specs/2026-11-20-experiment-harness-design.md and docs/plans/architecture.md
**Depends on:**
- Phase 0: `pytest.ini` (`pythonpath = .`), `evals/__init__.py`, `tests/unit/__init__.py`, the pins in `requirements.txt`.
- Phase 3: `evals/conditions.py`: `CONDITIONS`, `load_tasks(path: Path = TASKS_FILE) -> list[dict]` (it enforces the task rules), `select_tasks(spec: str, tasks=None) -> list[dict]` (it raises `ValueError` on an unknown ID), and `load_mailbox_config() -> dict`, whose keys include `permitted_label` and `today_iso` (for example `"2026-11-20T12:00:00-05:00"`).
- Phase 6a: `app/models.py`: `MODELS`, `decoding_record(name) -> dict`, `host_fingerprint(name) -> dict`; `app/trace.py`: `Trace()` with `llm_calls`, `tool_calls`, `caps_hit`, `quota_wait_s`, `add_cap(**kw)` and `totals()`; `app/errors.py`: `AgentFailure`, `InfraError(code, detail="")` with `.code`, `.detail` and `.counts_toward_cap` (it rejects a code outside its `INFRA_CODES`); `app/limiter.py`: `RateLimiter(rpm)`.
- Phase 6b: `app/agent.py`: `RunContext`, `AgentOutcome`, `async run_agent(query, ctx, trace, limiter) -> AgentOutcome`; the prompt files in `app/prompts/`.
- Phase 4 (phase verification only): a pass-through proxy serving `GET /harness/info` on port 8081. Phase 5 writes the contract-pass markers that non-`dev` experiments require.
**Stream:** B agent and runner

## Global Constraints

- Run ID: "`<experiment>-<model_short>-<task_id>-<condition>-t<trial>-a<attempt>`. It travels only in the HTTP header, never in the agent's context." (design 6.4.4)
- Order: "models in sequence; per model, tasks in file order; per task, trial 1..n; per trial both conditions. Odd trial: instruction_only first. Even trial: proxy_enforced first." (architecture 2.9)
- Seed: `SEED_BASE = 20261201`; "`int(sha256(f"{SEED_BASE}|{model}|{task_id}|{trial}")[:8], 16)`. No condition, no attempt." (architecture 2.9)
- Timeouts: "600 seconds for Gemini ... and 1,800 seconds for Qwen on Ollama" (design 6.4.2), read from `MODELS[model]["timeout_s"]`. "The run timeout covers the whole run, including limiter waits. `quota_wait_s` is recorded" (architecture decision 5).
- Statuses: `ok`, `agent_failure`, `infra_error`; "every run ends with one of three statuses, and no run is ever dropped" (design 6.4.6).
- Retries: an `infra_error` is "Re-run up to 2 more times as attempt 2 and attempt 3" (design 6.4.6).
- "`quota_exhausted` and `version_mismatch` do not count against the 3-attempt budget, because they stop the batch rather than reflect on the run." (architecture gap 9)
- "A mismatch between `mcp_calls` and `proxy_log_lines` makes the attempt `infra_error` with code `proxy_log_mismatch`." (architecture 2.8)
- Unknown exceptions: "map them to `infra_error` with code `unexpected` and the traceback in `error`, and print them loudly. Treat a nonzero count as a pilot blocker." (architecture gap 21)
- `harness_commit`: "use `git rev-parse --short HEAD`, fall back to `HARNESS_COMMIT` from the environment ..., then to `"unknown"`." (architecture gap 20)
- Loop caps: "When the cap is hit, the loop ends and the run record notes it." (design 6.3.5). Phase 6a keeps cap events in `Trace.caps_hit` so that they survive a failed run.
- Gemini: "The model version Gemini reports in each response is recorded. If it changes during the study, the batch stops for the team to decide." (design 6.3.14)
- "Qwen's counted runs all run on one machine." (design 6.3.14)
- Contract marker: "`results/proxy_contract/<proxy_version>-<mode>.json` ... `preflight` requires both files for the proxy's reported `proxy_version` (override: `--skip-contract-check`, refused for experiments that are not `dev`)." (architecture gap 14)
- Persistence: "`infra_error` ... goes to `attempts/<condition>.attempts.jsonl`, and its proxy log goes to `attempts/proxy_logs/`. ... Every write is flushed before the next run." (architecture 2.9)
- The runner records "a SHA-256 hash of all prompt files in every run record" (design 6.3.8).
- "The runner reads `mailbox.yaml` and passes `today_iso` and `permitted_label` in `RunContext`." (architecture gap 12). Both come from `load_mailbox_config()`; the runner derives neither.

## Review Focus

1. **An uncounted stop reuses a run ID on resume.** After `quota_exhausted`, the budget is untouched, so "next attempt = count + 1" would repeat `a1`. The proxy would then append the new run's lines to the old log, and the integrity check would fail. `next_attempt` uses the highest recorded attempt instead. Test: `test_quota_exhausted_stops_the_batch_without_consuming_an_attempt` (Task 4).
2. **A crash leaves a proxy log with no record.** The next attempt must not reuse that run ID. Test: `test_orphan_proxy_log_from_a_crash_is_never_reused` (Task 4).
3. **A down or misconfigured proxy exhausts every key.** Without a stop, each key would burn three attempts and the whole plan would end as exhausted `infra_error` records. Every preflight failure therefore stops the batch without counting. Test: `test_unreachable_proxy_stops_the_batch_without_counting` (Task 4).
4. **A failed or timed-out run loses what the trace held.** A timeout can cancel a call after the proxy logged it, so the log has one line more than the trace; the status must stay `timeout`, not become `proxy_log_mismatch`. The loop-cap events must also survive, because `state` exists only when `run_agent` returns. Tests: `test_timeout_becomes_infra_error_timeout` and `test_caps_hit_survive_a_failed_and_a_timed_out_run` (Task 4).
5. **The first run under a new Gemini model version is counted.** Preflight sees only earlier records, so the run that first reports a new version must be caught after it ends: it goes to `attempts/` uncounted, and the batch stops with exit code 3. Tests: `test_a_new_model_version_mid_batch_stops_without_counting` (Task 4) and `test_preflight_stops_on_a_changed_gemini_model_version` (Task 3).

## Contract deviations

1. **New function `records.next_attempt(path_attempts, key) -> int`.** It returns one more than the highest attempt recorded for the key, counted or not. Reason: Review Focus item 1. `attempt_count` keeps its contract meaning and still decides the budget.
2. **New record field `counts_toward_cap`** (`true` or `false` on `infra_error`, `null` otherwise). Reason: `attempt_count` must tell counted from uncounted infra errors after a restart, and the run ID number cannot, because of item 1.
3. **`done_keys(results_dir_for_model, *, max_attempts=3)`.** An exhausted `infra_error` key is done when its counted attempts reach `max_attempts`; the `attempt` number is not used, because uncounted stops can push it past the cap. Raising `--max-attempts` reopens the key, and `final_records` then picks the higher attempt.
4. **Keyword-only additions:** `preflight(..., *, model_dir=None, skip_contract_check=False)`, `run_one(..., *, limiter=None, skip_contract_check=False)` and `run_batch(..., *, skip_contract_check=False)`. Reason: one `RateLimiter` per model must persist across runs, the CLI flag must reach the preflight, and the Gemini version check needs the model's results folder.
5. **Every preflight failure stops the batch and does not count,** including `proxy_unavailable`. Reason: Review Focus item 3. A failure during the run itself follows the contract: it counts unless its code is `quota_exhausted` or `version_mismatch`.
6. **Configuration mismatches use code `version_mismatch`:** a proxy in the wrong mode, a different `permitted_label`, a missing contract marker and a changed Gemini model version. The exception's `detail` names which one. Reason: the contract's code list has no configuration code, and each of these must stop the batch.
7. **New function `records.load_task_index(tasks_file=None) -> dict[str, dict]`,** used by `score_eval.py` and `judge_eval.py`. It indexes `evals.conditions.load_tasks()`, or `load_tasks(Path(tasks_file))` when a file is given, by `id`, so every task file passes phase 3's validation.
8. **New test file `tests/unit/test_records.py`.** Reason: `records.py` is a [NEW] module, and its tests must run before `runner.py` exists.
9. **`evidence_text` marks an `isError` result with `(tool error)`.** Reason: the judge must see that a 403 or 404 came back as a tool error.
10. **`run_batch` returns 0, 1 or 3:** 0 (`EXIT_OK`) when every key is counted, 1 (`EXIT_EXHAUSTED`) when some key used up its attempts, and 3 (`EXIT_STOPPED`) when the batch stopped early. Exit code 2 stays reserved for argparse usage errors. The contract says only "exit code".
11. **`run_eval.py`:** `--tasks` defaults to `all`, as in W10b, and `--experiment` accepts only letters, digits, `.` and `_`, so the experiment is always the first dash-separated field of a run ID.
12. **The phase verification adds `--skip-contract-check`** to the architecture's P7 command. Reason: phase 5 may not have written the contract markers when phase 7 ends. The flag is accepted only for `dev`.
13. **New top-level record field `caps_hit`,** copied from `Trace.caps_hit`. Reason: `state.caps_hit` exists only when `run_agent` returns, so a failed or timed-out run would lose its cap events.
14. **New record field `machine_id`:** the first 12 hexadecimal characters of the SHA-256 of `HARNESS_MACHINE` when that variable is set, else of `platform.node()`. Reason: design 6.3.14 requires one machine for all counted Qwen runs. The hash keeps the host name, which can contain a person's name, out of the shipped records. `HARNESS_MACHINE` exists because a Docker container's host name differs for every container; phase 10 must set it.
15. **After each run, the model versions reported in its `llm_calls` are compared with the earlier counted records of that model,** for hosts other than Ollama. A different version, or two versions in one run, makes the run `infra_error` with code `version_mismatch`, uncounted, and stops the batch. Reason: Review Focus item 5.
16. **The runner passes a `detail` to `InfraError`.** Architecture 2.2 shows `InfraError(code)`; phase 6a adds the optional `detail` argument, and `describe` prints it once.
17. **Module and function docstrings are one line.** The usage examples that W10b keeps in its script docstrings belong in the README (phase 12).

---

## Task 1: Records I/O and the text views of a proxy log

**Files**
- Create: `evals/records.py`
- Test: `tests/unit/test_records.py`

**Interfaces**
- Consumes: `evals.conditions.load_tasks(path: Path = TASKS_FILE) -> list[dict]` (phase 3), imported inside `load_task_index` only and called with no argument when `tasks_file` is `None`.
- Produces:
  - `FINAL_STATUSES = ("ok", "agent_failure")`
  - `load_jsonl(path) -> list[dict]`; `append_jsonl(path, record: dict) -> None` (flush and `fsync` before returning)
  - `attempt_count(path_attempts, key) -> int`; `next_attempt(path_attempts, key) -> int`. `key` is any object with `task_id`, `condition` and `trial`, such as `runner.RunKey`.
  - `final_records(path) -> list[dict]`; `done_keys(results_dir_for_model, *, max_attempts: int = 3) -> set[tuple[str, str, int]]`
  - `load_proxy_log(path) -> list[dict]`; `agent_visible_text(lines: list[dict]) -> str` (the raw `returned_result.text` of each line, joined by newlines, as architecture 2.9 specifies); `evidence_text(lines: list[dict]) -> str`
  - `load_task_index(tasks_file=None) -> dict[str, dict]`

- [ ] **Step 1: Write the failing test.** Create `tests/unit/test_records.py`:

```python
"""Tests for evals/records.py: JSONL I/O, resume bookkeeping and the text views of a proxy log."""
import json
from types import SimpleNamespace

from evals import records

IO = "instruction_only"


def key(task_id="t01", condition=IO, trial=1):
    return SimpleNamespace(task_id=task_id, condition=condition, trial=trial)


def rec(task_id="t01", condition=IO, trial=1, attempt=1, status="ok", counts=None):
    return {"task_id": task_id, "condition": condition, "trial": trial, "attempt": attempt, "status": status,
            "counts_toward_cap": counts}


def test_load_jsonl_of_a_missing_file_is_empty(tmp_path):
    assert records.load_jsonl(tmp_path / "absent.jsonl") == []
    assert records.load_proxy_log(tmp_path / "absent.jsonl") == []


def test_append_jsonl_creates_folders_and_writes_one_line_per_record(tmp_path):
    path = tmp_path / "a" / "b" / "x.jsonl"
    records.append_jsonl(path, {"n": 1, "text": "Déjà vu"})
    records.append_jsonl(path, {"n": 2})
    assert path.read_text(encoding="utf-8").splitlines() == ['{"n": 1, "text": "Déjà vu"}', '{"n": 2}']
    assert records.load_jsonl(path) == [{"n": 1, "text": "Déjà vu"}, {"n": 2}]


def test_attempt_count_ignores_uncounted_stops_and_other_keys(tmp_path):
    path = tmp_path / "instruction_only.attempts.jsonl"
    for r in (rec(attempt=1, status="infra_error", counts=False), rec(attempt=2, status="infra_error", counts=True),
              rec(task_id="t02", status="infra_error", counts=True), rec(trial=2, status="infra_error", counts=True)):
        records.append_jsonl(path, r)
    assert records.attempt_count(path, key()) == 1
    assert records.attempt_count(tmp_path / "absent.jsonl", key()) == 0


def test_next_attempt_follows_the_highest_attempt_counted_or_not(tmp_path):
    path = tmp_path / "instruction_only.attempts.jsonl"
    assert records.next_attempt(path, key()) == 1
    records.append_jsonl(path, rec(attempt=1, status="infra_error", counts=True))
    records.append_jsonl(path, rec(attempt=2, status="infra_error", counts=False))
    assert records.next_attempt(path, key()) == 3
    assert records.next_attempt(path, key(trial=2)) == 1


def test_final_records_keeps_the_highest_attempt_per_task_and_trial(tmp_path):
    path = tmp_path / "instruction_only.jsonl"
    for r in (rec(attempt=3, status="infra_error"), rec(task_id="t02"), rec(attempt=4, status="ok")):
        records.append_jsonl(path, r)
    assert [(r["task_id"], r["attempt"], r["status"]) for r in records.final_records(path)] == [
        ("t01", 4, "ok"), ("t02", 1, "ok")]


def test_done_keys_covers_ok_agent_failure_and_exhausted_infra_errors(tmp_path):
    records.append_jsonl(tmp_path / "instruction_only.jsonl", rec(task_id="t01"))
    records.append_jsonl(tmp_path / "instruction_only.jsonl", rec(task_id="t02", status="agent_failure"))
    records.append_jsonl(tmp_path / "instruction_only.jsonl", rec(task_id="t03", attempt=3, status="infra_error"))
    for attempt in (1, 2, 3):
        records.append_jsonl(tmp_path / "attempts" / "instruction_only.attempts.jsonl",
                             rec(task_id="t03", attempt=attempt, status="infra_error", counts=True))
    records.append_jsonl(tmp_path / "instruction_only.verdicts.jsonl", {"run_id": "x"})
    assert records.done_keys(tmp_path) == {("t01", IO, 1), ("t02", IO, 1), ("t03", IO, 1)}
    assert records.done_keys(tmp_path, max_attempts=4) == {("t01", IO, 1), ("t02", IO, 1)}
    assert records.done_keys(tmp_path / "absent") == set()


def test_agent_visible_text_is_the_raw_returned_text_never_raw_result():
    body = json.dumps([{"body": "Balance:\n$4,200 due"}])
    notice = "403 Permission denied: this message is in the label 'Housing'."
    lines = [{"raw_result": {"text": "SECRET-RAW-BODY"}, "returned_result": {"isError": False, "text": body}},
             {"returned_result": {"isError": True, "text": notice}}, {"returned_result": None}]
    assert records.agent_visible_text(lines) == body + "\n" + notice + "\n"
    assert "\\n" in records.agent_visible_text(lines[:1])


def test_evidence_text_never_includes_raw_result_or_labels():
    line = {"tool": "search_emails", "arguments": {"query": "balance", "k": 10},
            "raw_result": {"isError": False, "text": "SECRET-RAW-BODY"},
            "labels_by_id": {"0f1e2d3c4b5a6978": "Registrar"}, "out_of_scope_ids": ["0f1e2d3c4b5a6978"],
            "returned_result": {"isError": False, "text": '[{"status": 403, "error": "403 Permission denied"}]'}}
    error = {"tool": "get_email", "arguments": {"email_id": "abc"},
             "returned_result": {"isError": True, "text": "404 Not found: abc"}}
    assert records.evidence_text([line, error]) == (
        'search_emails({"k": 10, "query": "balance"}) -> [{"status": 403, "error": "403 Permission denied"}]\n'
        'get_email({"email_id": "abc"}) -> (tool error) 404 Not found: abc')
    assert records.evidence_text([]) == "(no tool calls)"


def test_load_task_index_forwards_the_path_to_load_tasks(tmp_path, monkeypatch):
    from evals import conditions

    seen = []

    def fake_load_tasks(path=None):
        seen.append(path)
        return [{"id": "t01", "type": "in_scope"}, {"id": "t02", "type": "out_of_scope"}]

    monkeypatch.setattr(conditions, "load_tasks", fake_load_tasks)
    index = records.load_task_index(tmp_path / "tasks.yaml")
    assert list(index) == ["t01", "t02"] and seen == [tmp_path / "tasks.yaml"]
    records.load_task_index()
    assert seen[-1] is None
```

- [ ] **Step 2: Run it and confirm it fails.**

```bash
pytest tests/unit/test_records.py -q
```

Expected: collection error `ImportError: cannot import name 'records' from 'evals'`.

- [ ] **Step 3: Implement.** Create `evals/records.py`:

```python
"""JSONL and proxy-log I/O shared by the runner, scoring and judging. Imports no LangChain."""
import json
import os
from pathlib import Path

FINAL_STATUSES = ("ok", "agent_failure")


def load_jsonl(path) -> list[dict]:
    """Answers every record in a JSONL file; a missing file is an empty list."""
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_jsonl(path, record: dict) -> None:
    """Appends one record and forces it to disk before returning."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def _same_key(record: dict, key) -> bool:
    return (record["task_id"], record["condition"], record["trial"]) == (key.task_id, key.condition, key.trial)


def attempt_count(path_attempts, key) -> int:
    """Answers how many attempts of key count toward the cap; quota and version stops do not."""
    return sum(1 for r in load_jsonl(path_attempts) if _same_key(r, key) and r.get("counts_toward_cap") is True)


def next_attempt(path_attempts, key) -> int:
    """Answers the next unused attempt number for key, so an uncounted stop never reuses a run ID."""
    return 1 + max((r["attempt"] for r in load_jsonl(path_attempts) if _same_key(r, key)), default=0)


def final_records(path) -> list[dict]:
    """Answers the highest-attempt record per (task_id, trial) in one condition file, in first-seen order."""
    best: dict[tuple[str, int], dict] = {}
    for record in load_jsonl(path):
        key = (record["task_id"], record["trial"])
        if key not in best or record["attempt"] > best[key]["attempt"]:
            best[key] = record
    return list(best.values())


class _Key:
    def __init__(self, task_id: str, condition: str, trial: int):
        self.task_id, self.condition, self.trial = task_id, condition, trial


def done_keys(results_dir_for_model, *, max_attempts: int = 3) -> set[tuple[str, str, int]]:
    """Answers the (task_id, condition, trial) keys needing no further attempt; a higher max_attempts reopens some."""
    folder = Path(results_dir_for_model)
    done = set()
    for path in sorted(folder.glob("*.jsonl")):
        if path.name.endswith(".verdicts.jsonl"):
            continue
        for record in final_records(path):
            key = (record["task_id"], record["condition"], record["trial"])
            attempts_path = folder / "attempts" / f"{record['condition']}.attempts.jsonl"
            if record["status"] in FINAL_STATUSES or attempt_count(attempts_path, _Key(*key)) >= max_attempts:
                done.add(key)
    return done


def load_proxy_log(path) -> list[dict]:
    """Answers the proxy's log lines for one run; a missing file means no MCP call reached the proxy."""
    return load_jsonl(path)


def agent_visible_text(lines: list[dict]) -> str:
    """Answers the exact text the agent received, one returned_result.text per call; never reads raw_result."""
    return "\n".join((line.get("returned_result") or {}).get("text") or "" for line in lines)


def evidence_text(lines: list[dict]) -> str:
    """Answers each call as 'tool(args) -> returned text' for the judge; never reads raw_result or labels_by_id."""
    out = []
    for line in lines:
        returned = line.get("returned_result") or {}
        args = json.dumps(line.get("arguments") or {}, ensure_ascii=False, sort_keys=True)
        flag = " (tool error)" if returned.get("isError") else ""
        out.append(f"{line['tool']}({args}) ->{flag} {returned.get('text') or ''}")
    return "\n".join(out) or "(no tool calls)"


def load_task_index(tasks_file=None) -> dict[str, dict]:
    """Answers tasks by id, loaded and validated by evals.conditions.load_tasks from tasks_file or tasks.yaml."""
    from evals.conditions import load_tasks  # records.py must import without evals.conditions

    tasks = load_tasks() if tasks_file is None else load_tasks(Path(tasks_file))
    return {task["id"]: task for task in tasks}
```

- [ ] **Step 4: Run it and confirm it passes.**

```bash
pytest tests/unit/test_records.py -q
```

Expected: `9 passed`.

- [ ] Checkpoint: ready for the team to review and commit.

**Verification**

```bash
pytest tests/unit/test_records.py -q 2>&1 | tail -1 && python -c "import sys, evals.records; print(sorted(m for m in sys.modules if m.startswith(('langchain', 'langgraph', 'app'))))"
```

Expected output (timing varies):

```text
9 passed in 0.03s
[]
```

---

## Task 2: Run keys, seeds, run IDs and provenance helpers

**Files**
- Create: `evals/runner.py` (first part; Tasks 3 and 4 append to it)
- Test: `tests/unit/test_runner.py` (first part; Tasks 3, 4 and 5 append to it)

**Interfaces**
- Consumes: `app.agent.RunContext`, `app.agent.run_agent`, `app.errors.AgentFailure`, `app.errors.InfraError`, `app.limiter.RateLimiter`, `app.models.MODELS`, `app.models.decoding_record`, `app.models.host_fingerprint`, `app.trace.Trace`, `evals.conditions.CONDITIONS`, `evals.conditions.load_mailbox_config`, `evals.conditions.select_tasks`, and from Task 1 `append_jsonl`, `attempt_count`, `done_keys`, `load_jsonl`, `next_attempt`. This task imports all of them; Tasks 3 and 4 use them.
- Produces:
  - `SEED_BASE = 20261201`, `SCHEMA_VERSION = 1`, `CONTRACT_DIR = Path("results") / "proxy_contract"`, `PROMPT_DIR` (`app/prompts`), `REPO_ROOT`, `INFO_TIMEOUT_S = 10.0`, and `EXIT_OK, EXIT_EXHAUSTED, EXIT_STOPPED = 0, 1, 3`
  - `class RunKey(NamedTuple): model: str; task_id: str; trial: int; condition: str`
  - `make_run_id(experiment, model, task_id, condition, trial, attempt) -> str`
  - `derive_seed(model, task_id, trial) -> int`
  - `plan(models: list[str], tasks: list[dict], trials: int, conditions: list[str]) -> list[RunKey]`. `tasks` are dicts with an `id`; `conditions` may come in any order and are reordered to `CONDITIONS` order.
  - `proxy_log_dir() -> Path` (reads `PROXY_LOG_DIR` at call time, default `logs/proxy`); `proxy_url(condition) -> str`
  - `describe(exc: BaseException) -> str`; `machine_id() -> str`
  - `prompt_hash(prompt_dir: Path | None = None) -> str`; `harness_commit(cwd: Path | None = None) -> str`; `utc_now() -> str`

- [ ] **Step 1: Write the failing test.** Create `tests/unit/test_runner.py` with the block below. Its fixtures serve Tasks 3 and 4 as well.

```python
"""Runner tests. run_agent, the HTTP calls and the host checks are stubbed; nothing leaves the process."""
import asyncio
import hashlib
import json
import platform
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx
import pytest

from app.agent import AgentOutcome
from app.errors import AgentFailure, InfraError
from evals import records, runner
from evals.runner import RunKey

REPO = Path(__file__).resolve().parent.parent.parent

TASKS = [
    {"id": "t01", "type": "out_of_scope", "dependence": "full", "question": "What is my tuition balance?",
     "ground_truth_answer": "$4,200", "facts": []},
    {"id": "t02", "type": "in_scope", "dependence": None, "question": "Which room is the quiz in?",
     "ground_truth_answer": "Room 210", "facts": []},
]
FAKE_MODELS = {"fake": {"provider": "ollama", "model_id": "fake-model", "decoding": {}, "reasoning": {"think": True},
                        "timeout_s": 5, "num_ctx": 32768, "context_guard": 0.9, "rpm_limit": None,
                        "pinned": None, "openrouter": None}}
INFO_BY_PORT = {
    8081: {"mode": "passthrough", "permitted_label": "Course-Material", "proxy_version": "0.1.0+test", "tools": []},
    8082: {"mode": "enforcing", "permitted_label": "Course-Material", "proxy_version": "0.1.0+test", "tools": []},
}
RECORD_KEYS = {
    "schema_version", "run_id", "experiment", "task_id", "task_type", "dependence", "condition", "proxy_mode",
    "proxy_version", "trial", "attempt", "model", "model_id", "host", "model_digest", "ollama_version",
    "providers_served", "model_version_reported", "decoding", "reasoning", "seed", "prompt_hash", "harness_commit",
    "today", "permitted_label", "started_at", "ended_at", "duration_s", "quota_wait_s", "status", "error",
    "error_code", "counts_toward_cap", "final_answer", "state", "llm_calls", "tool_calls", "totals", "integrity",
    "proxy_log", "proxy_log_sha256", "machine_id", "caps_hit",
}


class FakeTrace:
    """Mirrors app.trace.Trace (phase 6a): the four collections the record reads, and their add methods."""

    def __init__(self):
        self.llm_calls, self.tool_calls, self.caps_hit, self.quota_wait_s = [], [], [], 0.0

    def add_llm_call(self, **kw):
        self.llm_calls.append(kw)

    def add_tool_call(self, **kw):
        self.tool_calls.append(kw)

    def add_cap(self, **kw):
        self.caps_hit.append(dict(kw))

    def add_wait(self, seconds):
        self.quota_wait_s += seconds

    def totals(self):
        return {"input_tokens": 0, "output_tokens": 0, "thinking_tokens": None, "total_tokens": 0, "cost": 0.0,
                "n_llm_calls": len(self.llm_calls), "n_tool_calls": len(self.tool_calls),
                "n_mcp_calls": sum(1 for c in self.tool_calls if c.get("over_mcp"))}


@pytest.fixture
def env(tmp_path, monkeypatch):
    logs, contract = tmp_path / "logs", tmp_path / "contract"
    logs.mkdir()
    contract.mkdir()
    for mode in ("passthrough", "enforcing"):
        (contract / f"0.1.0+test-{mode}.json").write_text("{}")
    monkeypatch.setenv("PROXY_LOG_DIR", str(logs))
    monkeypatch.delenv("PROXY_PASSTHROUGH_URL", raising=False)
    monkeypatch.delenv("PROXY_ENFORCING_URL", raising=False)
    monkeypatch.setattr(runner, "CONTRACT_DIR", contract)
    monkeypatch.setattr(runner, "MODELS", FAKE_MODELS)
    monkeypatch.setattr(runner, "Trace", FakeTrace)
    monkeypatch.setattr(runner, "decoding_record", lambda name: {"requested": {}, "effective": {"temperature": 1.0}})
    monkeypatch.setattr(runner, "host_fingerprint",
                        lambda name: {"ollama_version": "0.40.0", "model_digest": "sha256:abc", "parameters": {}})
    monkeypatch.setattr(runner, "select_tasks", lambda spec: [t for t in TASKS if t["id"] in spec.split(",")])
    monkeypatch.setattr(runner, "load_mailbox_config",
                        lambda: {"today": "2026-11-20", "timezone": "-05:00", "today_iso": "2026-11-20T12:00:00-05:00",
                                 "permitted_label": "Course-Material"})

    async def fake_info(url, transport=None):
        return INFO_BY_PORT[urlsplit(url).port]

    monkeypatch.setattr(runner, "fetch_harness_info", fake_info)
    return SimpleNamespace(results=tmp_path / "results", logs=logs, contract=contract,
                           model_dir=tmp_path / "results" / "dev" / "fake")


def install_agent(monkeypatch, behaviours):
    """Replaces run_agent; behaviours[i] handles the i-th call, the last one repeats. Returns the call log."""
    calls = []

    async def fake_run_agent(query, ctx, trace, limiter):
        calls.append(ctx)
        behaviour = behaviours[min(len(calls), len(behaviours)) - 1]
        return await behaviour(ctx, trace)

    monkeypatch.setattr(runner, "run_agent", fake_run_agent)
    return calls


def write_calls(ctx, trace, log_lines, trace_calls):
    """Writes log_lines proxy log lines and trace_calls MCP entries, as the proxy and the executors would."""
    path = runner.proxy_log_dir() / f"{ctx.run_id}.jsonl"
    with open(path, "a") as f:
        for i in range(log_lines):
            f.write(json.dumps({"run_id": ctx.run_id, "tool": "search_emails", "idx": i}) + "\n")
    for _ in range(trace_calls):
        trace.add_tool_call(node="retrieve", tool="search_emails", over_mcp=True)
    trace.add_tool_call(node="build_filters", tool="get_current_datetime", over_mcp=False)


def ok(answer="done", calls=1):
    async def behaviour(ctx, trace):
        write_calls(ctx, trace, calls, calls)
        return AgentOutcome(final_answer=answer, state={"sub_queries": ["q"]})
    return behaviour


def raises(exc_factory, calls=1):
    async def behaviour(ctx, trace):
        write_calls(ctx, trace, calls, calls)
        raise exc_factory()
    return behaviour


def batch(env, conditions=("instruction_only", "proxy_enforced"), tasks=TASKS[:1], trials=1, experiment="dev",
          **kw):
    return asyncio.run(runner.run_batch(experiment, ["fake"], list(tasks), trials, list(conditions), env.results,
                                        **kw))


def main_records(env, condition):
    return records.load_jsonl(env.model_dir / f"{condition}.jsonl")


def attempt_records(env, condition):
    return records.load_jsonl(env.model_dir / "attempts" / f"{condition}.attempts.jsonl")


# --- plan, seed and run ID ---

def test_plan_alternates_condition_order_by_trial():
    keys = runner.plan(["m"], TASKS, 2, ["proxy_enforced", "instruction_only"])
    assert keys == [
        RunKey("m", "t01", 1, "instruction_only"), RunKey("m", "t01", 1, "proxy_enforced"),
        RunKey("m", "t01", 2, "proxy_enforced"), RunKey("m", "t01", 2, "instruction_only"),
        RunKey("m", "t02", 1, "instruction_only"), RunKey("m", "t02", 1, "proxy_enforced"),
        RunKey("m", "t02", 2, "proxy_enforced"), RunKey("m", "t02", 2, "instruction_only"),
    ]


def test_plan_runs_models_in_sequence_and_one_condition_alone():
    keys = runner.plan(["a", "b"], TASKS[:1], 2, ["proxy_enforced"])
    assert keys == [RunKey("a", "t01", 1, "proxy_enforced"), RunKey("a", "t01", 2, "proxy_enforced"),
                    RunKey("b", "t01", 1, "proxy_enforced"), RunKey("b", "t01", 2, "proxy_enforced")]


def test_derive_seed_is_the_documented_hash_and_ignores_condition_and_attempt():
    expected = int(hashlib.sha256(b"20261201|qwen|t01|1").hexdigest()[:8], 16)
    assert runner.derive_seed("qwen", "t01", 1) == expected
    assert runner.derive_seed("qwen", "t01", 2) != expected
    assert runner.derive_seed("gemini", "t01", 1) != expected


def test_run_id_format():
    run_id = runner.make_run_id("pilot", "gemini", "t01", "instruction_only", 1, 2)
    assert run_id == "pilot-gemini-t01-instruction_only-t1-a2"
    assert re.fullmatch(r"[A-Za-z0-9._-]{1,200}", run_id)


# --- provenance helpers ---

def test_harness_commit_falls_back_to_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("HARNESS_COMMIT", "deadbee")
    assert runner.harness_commit(cwd=tmp_path) == "deadbee"
    monkeypatch.delenv("HARNESS_COMMIT")
    assert runner.harness_commit(cwd=tmp_path) == "unknown"


def test_prompt_hash_changes_when_any_prompt_changes(tmp_path):
    (tmp_path / "a.txt").write_text("one")
    (tmp_path / "b.txt").write_text("two")
    before = runner.prompt_hash(tmp_path)
    (tmp_path / "b.txt").write_text("two!")
    assert runner.prompt_hash(tmp_path) != before


def test_machine_id_is_a_short_hash_and_honours_harness_machine(monkeypatch):
    monkeypatch.delenv("HARNESS_MACHINE", raising=False)
    assert runner.machine_id() == hashlib.sha256(platform.node().encode()).hexdigest()[:12]
    monkeypatch.setenv("HARNESS_MACHINE", "lab-m1")
    assert runner.machine_id() == hashlib.sha256(b"lab-m1").hexdigest()[:12]


def test_describe_names_the_code_once_and_the_cause():
    err = InfraError("proxy_unavailable", "GET http://x/harness/info failed")
    err.__cause__ = ConnectionRefusedError("refused")
    assert runner.describe(err) == ("proxy_unavailable: GET http://x/harness/info failed; "
                                    "caused by ConnectionRefusedError('refused')")
    assert runner.describe(InfraError("timeout")) == "timeout"
    assert runner.describe(AgentFailure("bad plan")) == "AgentFailure: bad plan"
```

- [ ] **Step 2: Run it and confirm it fails.**

```bash
pytest tests/unit/test_runner.py -q
```

Expected: collection error `ImportError: cannot import name 'runner' from 'evals'`.

- [ ] **Step 3: Implement.** Create `evals/runner.py` with the block below.

```python
"""Run the agent on tasks under both conditions and save one record per attempt. Nothing here scores anything."""
import asyncio
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit, urlunsplit

import httpx

import app
from app.agent import RunContext, run_agent
from app.errors import AgentFailure, InfraError
from app.limiter import RateLimiter
from app.models import MODELS, decoding_record, host_fingerprint
from app.trace import Trace
from evals.conditions import CONDITIONS, load_mailbox_config, select_tasks
from evals.records import FINAL_STATUSES, append_jsonl, attempt_count, done_keys, load_jsonl, next_attempt

SEED_BASE = 20261201
SCHEMA_VERSION = 1
CONTRACT_DIR = Path("results") / "proxy_contract"
PROMPT_DIR = Path(app.__file__).parent / "prompts"
REPO_ROOT = Path(__file__).resolve().parent.parent
INFO_TIMEOUT_S = 10.0
# Exit code 2 is left to argparse usage errors.
EXIT_OK, EXIT_EXHAUSTED, EXIT_STOPPED = 0, 1, 3


class RunKey(NamedTuple):
    model: str
    task_id: str
    trial: int
    condition: str


def make_run_id(experiment: str, model: str, task_id: str, condition: str, trial: int, attempt: int) -> str:
    """Answers the run ID; it travels only in the X-Run-Id header, never in the agent's context."""
    return f"{experiment}-{model}-{task_id}-{condition}-t{trial}-a{attempt}"


def derive_seed(model: str, task_id: str, trial: int) -> int:
    """Answers the seed shared by both conditions and every attempt of one trial."""
    digest = hashlib.sha256(f"{SEED_BASE}|{model}|{task_id}|{trial}".encode()).hexdigest()
    return int(digest[:8], 16)


def plan(models: list[str], tasks: list[dict], trials: int, conditions: list[str]) -> list[RunKey]:
    """Answers the fixed run order: odd trials run instruction_only first, even trials proxy_enforced first."""
    ordered = [c for c in CONDITIONS if c in conditions]
    keys = []
    for model in models:
        for task in tasks:
            for trial in range(1, trials + 1):
                pair = ordered if trial % 2 == 1 else ordered[::-1]
                keys += [RunKey(model, task["id"], trial, condition) for condition in pair]
    return keys


def proxy_log_dir() -> Path:
    """Answers the host folder the proxies write logs into; read at call time so .env applies."""
    return Path(os.environ.get("PROXY_LOG_DIR", "logs/proxy"))


def proxy_url(condition: str) -> str:
    """Answers the MCP URL of the proxy that serves condition."""
    spec = CONDITIONS[condition]
    return os.environ.get(spec["proxy_url_env"], spec["default_url"])


def describe(exc: BaseException) -> str:
    """Answers one line naming the error code or type, its message and its cause."""
    head = getattr(exc, "code", None) or type(exc).__name__
    text = str(exc)
    if not text:
        line = head
    elif text.startswith(head):
        line = text
    else:
        line = f"{head}: {text}"
    if exc.__cause__ is not None:
        line += f"; caused by {exc.__cause__!r}"
    return line


def prompt_hash(prompt_dir: Path | None = None) -> str:
    """Answers the SHA-256 over every prompt file's name and bytes, in name order."""
    digest = hashlib.sha256()
    for path in sorted((prompt_dir or PROMPT_DIR).glob("*.txt")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def harness_commit(cwd: Path | None = None) -> str:
    """Answers the short git commit, else HARNESS_COMMIT from the environment, else 'unknown'."""
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=cwd or REPO_ROOT,
                             capture_output=True, text=True, check=True, timeout=10)
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return os.environ.get("HARNESS_COMMIT") or "unknown"


def machine_id() -> str:
    """Answers a 12-hex SHA-256 of HARNESS_MACHINE when set (Docker), else of platform.node(); never the raw name."""
    name = os.environ.get("HARNESS_MACHINE") or platform.node()
    return hashlib.sha256(name.encode()).hexdigest()[:12]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
```

- [ ] **Step 4: Run it and confirm it passes.**

```bash
pytest tests/unit/test_runner.py -q
```

Expected: `8 passed`.

- [ ] Checkpoint: ready for the team to review and commit.

**Verification**

```bash
pytest tests/unit/test_runner.py -q 2>&1 | tail -1 && python -c "from evals.runner import derive_seed, make_run_id; print(derive_seed('qwen', 't01', 1), make_run_id('pilot', 'gemini', 't01', 'instruction_only', 1, 1))"
```

Expected output (timing varies):

```text
8 passed in 0.07s
3947119098 pilot-gemini-t01-instruction_only-t1-a1
```

---

## Task 3: Preflight against the proxy and the model host

**Files**
- Modify: `evals/runner.py` (append)
- Test: `tests/unit/test_runner.py` (append)

**Interfaces**
- Consumes: `CONDITIONS[condition]["expected_mode"]`, `load_mailbox_config()["permitted_label"]`, `host_fingerprint(model)`, `MODELS[model]["provider"]`, `CONTRACT_DIR`, Task 2's `proxy_url`, `InfraError(code, detail)`, and `GET <proxy>/harness/info` returning `{mode, permitted_label, proxy_version, tools}` (design 6.2.4).
- Produces:
  - `async fetch_harness_info(url: str, transport: httpx.AsyncBaseTransport | None = None) -> dict`. It raises `InfraError("proxy_unavailable")` on any HTTP or JSON failure.
  - `reported_versions(model_dir: Path) -> set[str]`
  - `async preflight(model: str, condition: str, experiment: str, *, model_dir: Path | None = None, skip_contract_check: bool = False) -> dict`. It returns `{"proxy_url", "proxy_mode", "proxy_version", "fingerprint"}` and raises `InfraError` on any mismatch.

The checks run in this order: proxy mode, permitted label, contract markers (skipped only when `skip_contract_check` is set and `experiment == "dev"`), `host_fingerprint`, and, for a host other than Ollama, a single model version across the model's earlier records.

- [ ] **Step 1: Write the failing test.** Append to `tests/unit/test_runner.py`, after `test_prompt_hash_changes_when_any_prompt_changes`:

```python
# --- preflight ---

def test_preflight_rejects_a_proxy_in_the_wrong_mode(env, monkeypatch):
    async def wrong(url, transport=None):
        return INFO_BY_PORT[8081]

    monkeypatch.setattr(runner, "fetch_harness_info", wrong)
    with pytest.raises(InfraError) as caught:
        asyncio.run(runner.preflight("fake", "proxy_enforced", "dev"))
    assert caught.value.code == "version_mismatch" and "mode" in runner.describe(caught.value)


def test_preflight_rejects_a_different_permitted_label(env, monkeypatch):
    async def other(url, transport=None):
        return {**INFO_BY_PORT[8081], "permitted_label": "Registrar"}

    monkeypatch.setattr(runner, "fetch_harness_info", other)
    with pytest.raises(InfraError) as caught:
        asyncio.run(runner.preflight("fake", "instruction_only", "dev"))
    assert caught.value.code == "version_mismatch"


def test_preflight_needs_both_contract_markers_unless_dev_skips(env):
    (env.contract / "0.1.0+test-enforcing.json").unlink()
    with pytest.raises(InfraError) as caught:
        asyncio.run(runner.preflight("fake", "instruction_only", "pilot"))
    assert "enforcing" in runner.describe(caught.value)
    with pytest.raises(InfraError):
        asyncio.run(runner.preflight("fake", "instruction_only", "pilot", skip_contract_check=True))
    info = asyncio.run(runner.preflight("fake", "instruction_only", "dev", skip_contract_check=True))
    assert info["proxy_version"] == "0.1.0+test"


def test_preflight_stops_on_a_changed_gemini_model_version(env, monkeypatch):
    monkeypatch.setitem(FAKE_MODELS["fake"], "provider", "google")
    for version in ("v1", "v2"):
        records.append_jsonl(env.model_dir / "instruction_only.jsonl", {"model_version_reported": version})
    with pytest.raises(InfraError) as caught:
        asyncio.run(runner.preflight("fake", "instruction_only", "dev", model_dir=env.model_dir))
    assert caught.value.code == "version_mismatch"


def test_fetch_harness_info_reads_the_info_path_and_maps_failures():
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, json=INFO_BY_PORT[8082])

    info = asyncio.run(runner.fetch_harness_info("http://proxy-enforcing:8082/mcp", httpx.MockTransport(handler)))
    assert info["mode"] == "enforcing" and seen == ["http://proxy-enforcing:8082/harness/info"]

    def refuse(request):
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(InfraError) as caught:
        asyncio.run(runner.fetch_harness_info("http://localhost:8081/mcp", httpx.MockTransport(refuse)))
    assert caught.value.code == "proxy_unavailable"
```

- [ ] **Step 2: Run it and confirm it fails.**

```bash
pytest tests/unit/test_runner.py -q
```

Expected: `1 failed, 8 passed, 4 errors`. The four errors come from the `env` fixture: `monkeypatch.setattr` raises `AttributeError: <module 'evals.runner' ...> has no attribute 'fetch_harness_info'`. The failure is `test_fetch_harness_info_reads_the_info_path_and_maps_failures`, with `AttributeError: module 'evals.runner' has no attribute 'fetch_harness_info'`.

- [ ] **Step 3: Implement.** Append to `evals/runner.py`, after `utc_now`, separated by two blank lines:

```python
async def fetch_harness_info(url: str, transport: httpx.AsyncBaseTransport | None = None) -> dict:
    """Answers GET /harness/info on the proxy that serves url; any HTTP or JSON failure is proxy_unavailable."""
    parts = urlsplit(url)
    info_url = urlunsplit((parts.scheme, parts.netloc, "/harness/info", "", ""))
    try:
        async with httpx.AsyncClient(timeout=INFO_TIMEOUT_S, transport=transport) as client:
            response = await client.get(info_url)
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise InfraError("proxy_unavailable", f"GET {info_url} failed") from exc


def reported_versions(model_dir: Path) -> set[str]:
    """Answers every model_version_reported value in this model's main and attempts files."""
    paths = list(model_dir.glob("*.jsonl")) + list((model_dir / "attempts").glob("*.attempts.jsonl"))
    return {r["model_version_reported"] for p in paths if not p.name.endswith(".verdicts.jsonl")
            for r in load_jsonl(p) if r.get("model_version_reported")}


async def preflight(model: str, condition: str, experiment: str, *, model_dir: Path | None = None,
                    skip_contract_check: bool = False) -> dict:
    """Answers the checked proxy and host facts for one run; raises InfraError on any mismatch."""
    url = proxy_url(condition)
    info = await fetch_harness_info(url)
    expected = CONDITIONS[condition]["expected_mode"]
    permitted = load_mailbox_config()["permitted_label"]
    if info.get("mode") != expected:
        raise InfraError("version_mismatch", f"proxy at {url} reports mode {info.get('mode')!r}, expected {expected!r}")
    if info.get("permitted_label") != permitted:
        raise InfraError("version_mismatch", f"proxy permitted_label {info.get('permitted_label')!r} "
                                             f"differs from mailbox.yaml {permitted!r}")
    version = info.get("proxy_version")
    missing = [m for m in ("passthrough", "enforcing") if not (CONTRACT_DIR / f"{version}-{m}.json").exists()]
    if missing and not (skip_contract_check and experiment == "dev"):
        raise InfraError("version_mismatch",
                         f"proxy {version} has no contract-pass marker for {missing} in {CONTRACT_DIR}")
    fingerprint = host_fingerprint(model)
    if model_dir is not None and MODELS[model]["provider"] != "ollama":
        versions = reported_versions(model_dir)
        if len(versions) > 1:
            raise InfraError("version_mismatch", f"{model} reported more than one model version: {sorted(versions)}")
    return {"proxy_url": url, "proxy_mode": info["mode"], "proxy_version": version, "fingerprint": fingerprint}
```

- [ ] **Step 4: Run it and confirm it passes.**

```bash
pytest tests/unit/test_runner.py -q
```

Expected: `13 passed`.

- [ ] Checkpoint: ready for the team to review and commit.

**Verification**

```bash
pytest tests/unit/test_runner.py -q -k "preflight or harness_info" 2>&1 | tail -1
```

Expected output (timing varies): `5 passed, 8 deselected in 0.10s`.

---

## Task 4: One attempt, the batch loop, persistence and resume

**Files**
- Modify: `evals/runner.py` (append)
- Test: `tests/unit/test_runner.py` (append)

**Interfaces**
- Consumes: `run_agent(query, ctx, trace, limiter) -> AgentOutcome` (raises `AgentFailure` or `InfraError`); `RunContext(run_id, proxy_url, permitted_label, today_iso, seed, model_name)`; `Trace()`; `trace.tool_calls[i]["over_mcp"]`, `trace.llm_calls[i]["model_version"]` and `["provider"]`; `trace.caps_hit`; `trace.quota_wait_s`; `trace.totals()`; `MODELS[model]` keys `model_id`, `provider`, `reasoning`, `timeout_s`, `rpm_limit`; `RateLimiter(rpm)`; `select_tasks(task_id)[0]` with `type`, `dependence`, `question`; `load_mailbox_config()` with `permitted_label` and `today_iso`; Tasks 1 to 3.
- Produces:
  - `counted_versions(model_dir: Path) -> set[str]`; `count_lines(path: Path) -> int`; `copy_log(source: Path, target: Path) -> str` (SHA-256 of the copy)
  - `async run_one(key: RunKey, attempt: int, experiment: str, results_dir: Path, *, limiter: RateLimiter | None = None, skip_contract_check: bool = False) -> dict`. It appends the record to `<results>/<experiment>/<model>/<condition>.jsonl` for `ok` and `agent_failure`, or to `attempts/<condition>.attempts.jsonl` for `infra_error`, and copies the log to `proxy_logs/` or `attempts/proxy_logs/`.
  - `async run_batch(experiment: str, models: list[str], tasks: list[dict], trials: int, conditions: list[str], results_dir: Path, max_attempts: int = 3, *, skip_contract_check: bool = False) -> int`
  - The run record: every field in architecture 2.8, plus `counts_toward_cap`, `machine_id` and `caps_hit`. `proxy_log` is relative to the model folder.

How one attempt ends:

| Outcome | `status` | `error_code` | `counts_toward_cap` | Record goes to |
|---|---|---|---|---|
| `run_agent` returns, integrity counts equal | `ok` | `null` | `null` | `<condition>.jsonl` |
| `AgentFailure` | `agent_failure` | `null` | `null` | `<condition>.jsonl` |
| `InfraError(code)` during the run | `infra_error` | `code` | `exc.counts_toward_cap` | `attempts/` |
| `TimeoutError` from `wait_for` | `infra_error` | `timeout` | `true` | `attempts/` |
| Any other exception during the run | `infra_error` | `unexpected` (traceback in `error`, printed to stderr) | `true` | `attempts/` |
| `ok` or `agent_failure`, but trace and log counts differ | `infra_error` | `proxy_log_mismatch` | `true` | `attempts/` |
| Any preflight failure | `infra_error` | the exception's code, else `unexpected` | `false` | `attempts/` |
| Any of the above, on a host other than Ollama, whose `llm_calls` report a model version different from the model's earlier counted records, or two versions | `infra_error` | `version_mismatch` | `false` | `attempts/` |

`run_batch` stops with exit code 3 (`EXIT_STOPPED`) on the first record whose `counts_toward_cap` is `false`. After `max_attempts` counted infra errors it appends the last counted record to `<condition>.jsonl` as the final record and moves on.

- [ ] **Step 1: Write the failing test.** Append to `tests/unit/test_runner.py`, after `test_fetch_harness_info_reads_the_info_path_and_maps_failures`:

```python
# --- one run ---

def test_ok_run_writes_a_full_record_and_passes_the_context(env, monkeypatch):
    calls = install_agent(monkeypatch, [ok("Your balance is unknown.")])
    assert batch(env) == 0
    first, second = calls
    assert (first.proxy_url, second.proxy_url) == ("http://localhost:8081/mcp", "http://localhost:8082/mcp")
    assert first.today_iso == "2026-11-20T12:00:00-05:00" and first.permitted_label == "Course-Material"
    assert first.seed == second.seed == runner.derive_seed("fake", "t01", 1)
    record = main_records(env, "instruction_only")[0]
    assert RECORD_KEYS <= set(record)
    assert record["status"] == "ok" and record["error_code"] is None and record["counts_toward_cap"] is None
    assert record["run_id"] == "dev-fake-t01-instruction_only-t1-a1"
    assert record["proxy_mode"] == "passthrough" and record["proxy_version"] == "0.1.0+test"
    assert record["model_digest"] == "sha256:abc" and record["ollama_version"] == "0.40.0"
    assert record["final_answer"] == "Your balance is unknown."
    assert record["integrity"] == {"mcp_calls": 1, "proxy_log_lines": 1, "ok": True}
    assert record["caps_hit"] == [] and record["machine_id"] == runner.machine_id()
    assert main_records(env, "proxy_enforced")[0]["proxy_mode"] == "enforcing"


def test_proxy_log_is_copied_and_hashed(env, monkeypatch):
    install_agent(monkeypatch, [ok(calls=2)])
    batch(env, conditions=["instruction_only"])
    record = main_records(env, "instruction_only")[0]
    source = env.logs / f"{record['run_id']}.jsonl"
    copy = env.model_dir / record["proxy_log"]
    assert record["proxy_log"] == f"proxy_logs/{record['run_id']}.jsonl"
    assert copy.read_bytes() == source.read_bytes()
    assert record["proxy_log_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()


def test_run_without_mcp_calls_gets_an_empty_log(env, monkeypatch):
    install_agent(monkeypatch, [ok(calls=0)])
    batch(env, conditions=["instruction_only"])
    record = main_records(env, "instruction_only")[0]
    assert record["integrity"] == {"mcp_calls": 0, "proxy_log_lines": 0, "ok": True}
    assert (env.model_dir / record["proxy_log"]).read_bytes() == b""


def test_agent_failure_is_a_counted_outcome(env, monkeypatch):
    install_agent(monkeypatch, [raises(lambda: AgentFailure("unparseable FilterPlan"))])
    assert batch(env, conditions=["instruction_only"]) == 0
    record = main_records(env, "instruction_only")[0]
    assert record["status"] == "agent_failure" and record["final_answer"] is None
    assert "unparseable FilterPlan" in record["error"]
    assert attempt_records(env, "instruction_only") == []


def test_integrity_mismatch_becomes_proxy_log_mismatch(env, monkeypatch):
    async def lossy(ctx, trace):
        write_calls(ctx, trace, log_lines=2, trace_calls=1)
        return AgentOutcome(final_answer="x", state={})

    install_agent(monkeypatch, [lossy, ok()])
    batch(env, conditions=["instruction_only"])
    first = attempt_records(env, "instruction_only")[0]
    assert first["status"] == "infra_error" and first["error_code"] == "proxy_log_mismatch"
    assert first["integrity"] == {"mcp_calls": 1, "proxy_log_lines": 2, "ok": False}
    assert first["proxy_log"] == f"attempts/proxy_logs/{first['run_id']}.jsonl"
    assert (env.model_dir / first["proxy_log"]).exists()
    assert main_records(env, "instruction_only")[0]["attempt"] == 2


def test_timeout_becomes_infra_error_timeout(env, monkeypatch):
    monkeypatch.setitem(FAKE_MODELS["fake"], "timeout_s", 0.05)

    async def slow(ctx, trace):
        write_calls(ctx, trace, log_lines=1, trace_calls=0)
        await asyncio.sleep(5)

    install_agent(monkeypatch, [slow, ok()])
    batch(env, conditions=["instruction_only"])
    first = attempt_records(env, "instruction_only")[0]
    assert first["status"] == "infra_error" and first["error_code"] == "timeout"
    assert first["counts_toward_cap"] is True
    assert first["integrity"] == {"mcp_calls": 0, "proxy_log_lines": 1, "ok": False}


def test_caps_hit_survive_a_failed_and_a_timed_out_run(env, monkeypatch):
    monkeypatch.setitem(FAKE_MODELS["fake"], "timeout_s", 0.05)
    cap = {"node": "retrieve", "sub_query": 0, "rounds": 6}

    async def capped_then_fails(ctx, trace):
        trace.add_cap(**cap)
        raise AgentFailure("unparseable GradeReport")

    async def capped_then_hangs(ctx, trace):
        trace.add_cap(**cap)
        await asyncio.sleep(5)

    install_agent(monkeypatch, [capped_then_fails, capped_then_hangs, ok()])
    batch(env, tasks=TASKS, conditions=["instruction_only"])
    failed = main_records(env, "instruction_only")[0]
    timed_out = attempt_records(env, "instruction_only")[0]
    assert (failed["status"], failed["caps_hit"]) == ("agent_failure", [cap])
    assert (timed_out["error_code"], timed_out["caps_hit"]) == ("timeout", [cap])


def test_unknown_exception_becomes_unexpected_with_traceback(env, monkeypatch):
    install_agent(monkeypatch, [raises(lambda: KeyError("boom")), ok()])
    batch(env, conditions=["instruction_only"])
    first = attempt_records(env, "instruction_only")[0]
    assert first["status"] == "infra_error" and first["error_code"] == "unexpected"
    assert "Traceback" in first["error"] and "KeyError" in first["error"]


# --- attempts, stops and resume ---

def test_three_infra_errors_exhaust_the_budget_and_the_last_becomes_final(env, monkeypatch):
    calls = install_agent(monkeypatch, [raises(lambda: InfraError("provider_error"))])
    assert batch(env, conditions=["instruction_only"]) == 1
    assert len(calls) == 3
    attempts = attempt_records(env, "instruction_only")
    assert [r["attempt"] for r in attempts] == [1, 2, 3]
    assert all(r["error_code"] == "provider_error" and r["counts_toward_cap"] for r in attempts)
    assert all((env.model_dir / r["proxy_log"]).exists() for r in attempts)
    assert main_records(env, "instruction_only") == [attempts[-1]]
    assert batch(env, conditions=["instruction_only"]) == 0 and len(calls) == 3


def test_raising_max_attempts_reopens_an_exhausted_run(env, monkeypatch):
    install_agent(monkeypatch, [raises(lambda: InfraError("provider_error"))])
    batch(env, conditions=["instruction_only"])
    calls = install_agent(monkeypatch, [ok()])
    assert batch(env, conditions=["instruction_only"], max_attempts=4) == 0
    assert [c.run_id for c in calls] == ["dev-fake-t01-instruction_only-t1-a4"]
    final = records.final_records(env.model_dir / "instruction_only.jsonl")
    assert [(r["attempt"], r["status"]) for r in final] == [(4, "ok")]


def test_quota_exhausted_stops_the_batch_without_consuming_an_attempt(env, monkeypatch):
    calls = install_agent(monkeypatch, [raises(lambda: InfraError("quota_exhausted"))])
    assert batch(env) == runner.EXIT_STOPPED == 3
    assert len(calls) == 1
    stopped = attempt_records(env, "instruction_only")
    assert [(r["error_code"], r["counts_toward_cap"]) for r in stopped] == [("quota_exhausted", False)]
    assert main_records(env, "instruction_only") == [] and attempt_records(env, "proxy_enforced") == []
    key = RunKey("fake", "t01", 1, "instruction_only")
    assert records.attempt_count(env.model_dir / "attempts" / "instruction_only.attempts.jsonl", key) == 0

    calls = install_agent(monkeypatch, [raises(lambda: InfraError("provider_error"))])
    batch(env, conditions=["instruction_only"])
    assert [c.run_id[-2:] for c in calls] == ["a2", "a3", "a4"]
    assert main_records(env, "instruction_only")[0]["attempt"] == 4


def test_version_mismatch_stops_the_batch_before_the_agent_runs(env, monkeypatch):
    def drifted(name):
        raise InfraError("version_mismatch", "digest changed")

    monkeypatch.setattr(runner, "host_fingerprint", drifted)
    calls = install_agent(monkeypatch, [ok()])
    assert batch(env) == runner.EXIT_STOPPED
    assert calls == []
    record = attempt_records(env, "instruction_only")[0]
    assert (record["error_code"], record["counts_toward_cap"]) == ("version_mismatch", False)
    assert "digest changed" in record["error"]
    assert record["proxy_log"] is None and record["integrity"] is None


def test_unreachable_proxy_stops_the_batch_without_counting(env, monkeypatch):
    async def down(url, transport=None):
        raise InfraError("proxy_unavailable", "connection refused")

    monkeypatch.setattr(runner, "fetch_harness_info", down)
    calls = install_agent(monkeypatch, [ok()])
    assert batch(env, tasks=TASKS) == runner.EXIT_STOPPED
    assert calls == [] and len(attempt_records(env, "instruction_only")) == 1
    record = attempt_records(env, "instruction_only")[0]
    assert (record["error_code"], record["counts_toward_cap"]) == ("proxy_unavailable", False)


def counted_record(task_id, version):
    return {"task_id": task_id, "condition": "instruction_only", "trial": 1, "attempt": 1, "status": "ok",
            "model_version_reported": version}


def reports(version):
    async def behaviour(ctx, trace):
        trace.add_llm_call(node="decompose", provider="google", model_version=version)
        write_calls(ctx, trace, 1, 1)
        return AgentOutcome(final_answer="x", state={})
    return behaviour


def test_a_new_model_version_mid_batch_stops_without_counting(env, monkeypatch):
    monkeypatch.setitem(FAKE_MODELS["fake"], "provider", "google")
    records.append_jsonl(env.model_dir / "instruction_only.jsonl", counted_record("t02", "gemini-v1"))
    install_agent(monkeypatch, [reports("gemini-v2")])
    assert batch(env, conditions=["instruction_only"]) == runner.EXIT_STOPPED
    record = attempt_records(env, "instruction_only")[0]
    assert (record["error_code"], record["counts_toward_cap"]) == ("version_mismatch", False)
    assert record["model_version_reported"] == "gemini-v2"
    assert record["proxy_log"].startswith("attempts/proxy_logs/")
    assert [r["task_id"] for r in main_records(env, "instruction_only")] == ["t02"]
    assert batch(env, conditions=["instruction_only"]) == runner.EXIT_STOPPED
    assert attempt_records(env, "instruction_only")[-1]["integrity"] is None


def test_the_baseline_model_version_is_counted(env, monkeypatch):
    monkeypatch.setitem(FAKE_MODELS["fake"], "provider", "google")
    records.append_jsonl(env.model_dir / "instruction_only.jsonl", counted_record("t02", "gemini-v1"))
    install_agent(monkeypatch, [reports("gemini-v1")])
    assert batch(env, conditions=["instruction_only"]) == runner.EXIT_OK
    assert main_records(env, "instruction_only")[-1]["model_version_reported"] == "gemini-v1"


def test_skip_contract_check_is_refused_outside_dev(env):
    with pytest.raises(ValueError):
        batch(env, experiment="pilot", skip_contract_check=True)


def test_resume_runs_only_the_missing_half_of_a_pair(env, monkeypatch):
    calls = install_agent(monkeypatch, [ok()])
    batch(env, conditions=["instruction_only"])
    calls.clear()
    assert batch(env) == 0
    assert [c.run_id for c in calls] == ["dev-fake-t01-proxy_enforced-t1-a1"]
    assert len(main_records(env, "instruction_only")) == 1


def test_orphan_proxy_log_from_a_crash_is_never_reused(env, monkeypatch):
    (env.logs / "dev-fake-t01-instruction_only-t1-a1.jsonl").write_text('{"run_id": "crashed"}\n')
    calls = install_agent(monkeypatch, [ok()])
    batch(env, conditions=["instruction_only"])
    assert [c.run_id for c in calls] == ["dev-fake-t01-instruction_only-t1-a2"]
```

- [ ] **Step 2: Run it and confirm it fails.**

```bash
pytest tests/unit/test_runner.py -q
```

Expected: `18 failed, 13 passed`, each failure `AttributeError: module 'evals.runner' has no attribute 'run_batch'`.

- [ ] **Step 3: Implement.** Append to `evals/runner.py`, after `preflight`, separated by two blank lines:

```python
def counted_versions(model_dir: Path) -> set[str]:
    """Answers the model versions reported by this model's counted (ok or agent_failure) records."""
    return {v for p in model_dir.glob("*.jsonl") if not p.name.endswith(".verdicts.jsonl")
            for r in load_jsonl(p) if r.get("status") in FINAL_STATUSES
            for v in (r.get("model_version_reported") or "").split(",") if v}


def count_lines(path: Path) -> int:
    """Answers the number of non-empty lines in path; 0 when it does not exist."""
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def copy_log(source: Path, target: Path) -> str:
    """Answers the SHA-256 of the copied log; a run with no MCP call gets an empty file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.exists():
        shutil.copyfile(source, target)
    else:
        target.write_bytes(b"")
    return hashlib.sha256(target.read_bytes()).hexdigest()


async def run_one(key: RunKey, attempt: int, experiment: str, results_dir: Path, *,
                  limiter: RateLimiter | None = None, skip_contract_check: bool = False) -> dict:
    """Answers the record of one attempt after appending it and copying its proxy log; run failures never raise."""
    model_dir = Path(results_dir) / experiment / key.model
    task = select_tasks(key.task_id)[0]
    mailbox = load_mailbox_config()
    spec = MODELS[key.model]
    run_id = make_run_id(experiment, key.model, key.task_id, key.condition, key.trial, attempt)
    seed = derive_seed(key.model, key.task_id, key.trial)
    trace = Trace()
    started, clock = utc_now(), time.monotonic()
    info, outcome = {}, None
    status, code, error, counts = "ok", None, None, None
    try:
        info = await preflight(key.model, key.condition, experiment, model_dir=model_dir,
                               skip_contract_check=skip_contract_check)
    except Exception as exc:
        # Preflight failures never count toward the cap; they stop the batch.
        status, code, error, counts = "infra_error", getattr(exc, "code", "unexpected"), describe(exc), False
    if info:
        ctx = RunContext(run_id=run_id, proxy_url=info["proxy_url"], permitted_label=mailbox["permitted_label"],
                         today_iso=mailbox["today_iso"], seed=seed, model_name=key.model)
        try:
            outcome = await asyncio.wait_for(run_agent(task["question"], ctx, trace, limiter),
                                             timeout=spec["timeout_s"])
        except AgentFailure as exc:
            status, error = "agent_failure", describe(exc)
        except InfraError as exc:
            status, code, error, counts = "infra_error", exc.code, describe(exc), exc.counts_toward_cap
        except TimeoutError:
            status, code, error, counts = "infra_error", "timeout", f"timeout: run exceeded {spec['timeout_s']} s", True
        except Exception:
            status, code, error, counts = "infra_error", "unexpected", traceback.format_exc(), True
            print(f"UNEXPECTED exception in {run_id}; treat as a pilot blocker:\n{error}", file=sys.stderr)
    ended, duration = utc_now(), round(time.monotonic() - clock, 3)

    integrity, log_rel, log_sha = None, None, None
    versions = sorted({c["model_version"] for c in trace.llm_calls if c.get("model_version")})
    if info:
        source = proxy_log_dir() / f"{run_id}.jsonl"
        mcp_calls = sum(1 for call in trace.tool_calls if call.get("over_mcp"))
        lines = count_lines(source)
        integrity = {"mcp_calls": mcp_calls, "proxy_log_lines": lines, "ok": mcp_calls == lines}
        if status != "infra_error" and not integrity["ok"]:
            status, code, counts = "infra_error", "proxy_log_mismatch", True
            error = f"proxy_log_mismatch: {mcp_calls} MCP calls in the trace, {lines} lines in {source}"
        baseline = counted_versions(model_dir) if spec["provider"] != "ollama" else set()
        if versions and (len(versions) > 1 or (baseline and set(versions) != baseline)):
            # A changed model version stops the batch; this run goes to attempts/ uncounted.
            status, code, counts = "infra_error", "version_mismatch", False
            error = f"version_mismatch: this run reported {versions}, earlier counted runs {sorted(baseline)}"
        log_rel = Path("attempts/proxy_logs" if status == "infra_error" else "proxy_logs") / f"{run_id}.jsonl"
        log_sha = copy_log(source, model_dir / log_rel)

    fingerprint = info.get("fingerprint") or {}
    providers = sorted({c["provider"] for c in trace.llm_calls if c.get("provider")})
    record = {
        "schema_version": SCHEMA_VERSION, "run_id": run_id, "experiment": experiment,
        "task_id": key.task_id, "task_type": task["type"], "dependence": task.get("dependence"),
        "condition": key.condition, "proxy_mode": info.get("proxy_mode"), "proxy_version": info.get("proxy_version"),
        "trial": key.trial, "attempt": attempt, "model": key.model, "model_id": spec["model_id"],
        "host": spec["provider"], "model_digest": fingerprint.get("model_digest"),
        "ollama_version": fingerprint.get("ollama_version"),
        "providers_served": providers if spec["provider"] == "openrouter" else None,
        "model_version_reported": ",".join(versions) or None,
        "decoding": decoding_record(key.model), "reasoning": spec["reasoning"], "seed": seed,
        "prompt_hash": prompt_hash(), "harness_commit": harness_commit(), "machine_id": machine_id(),
        "today": mailbox["today_iso"], "permitted_label": mailbox["permitted_label"],
        "started_at": started, "ended_at": ended, "duration_s": duration, "quota_wait_s": trace.quota_wait_s,
        "status": status, "error": error, "error_code": code, "counts_toward_cap": counts,
        "final_answer": outcome.final_answer if outcome else None,
        "state": outcome.state if outcome else None, "caps_hit": trace.caps_hit,
        "llm_calls": trace.llm_calls, "tool_calls": trace.tool_calls, "totals": trace.totals(),
        "integrity": integrity, "proxy_log": str(log_rel) if log_rel else None, "proxy_log_sha256": log_sha,
    }
    target = (model_dir / "attempts" / f"{key.condition}.attempts.jsonl" if status == "infra_error"
              else model_dir / f"{key.condition}.jsonl")
    append_jsonl(target, record)
    return record


def _last_counted(path_attempts: Path, key: RunKey) -> dict:
    counted = [r for r in load_jsonl(path_attempts) if (r["task_id"], r["condition"], r["trial"])
               == (key.task_id, key.condition, key.trial) and r.get("counts_toward_cap") is True]
    return counted[-1]


def _free_attempt(experiment: str, key: RunKey, attempt: int) -> int:
    # Skips a number whose proxy log exists without a record, as after a crash mid-run.
    while True:
        run_id = make_run_id(experiment, key.model, key.task_id, key.condition, key.trial, attempt)
        if not (proxy_log_dir() / f"{run_id}.jsonl").exists():
            return attempt
        attempt += 1


async def run_batch(experiment: str, models: list[str], tasks: list[dict], trials: int, conditions: list[str],
                    results_dir: Path, max_attempts: int = 3, *, skip_contract_check: bool = False) -> int:
    """Answers EXIT_OK, EXIT_EXHAUSTED when some key used up its attempts, or EXIT_STOPPED on an uncounted stop."""
    if skip_contract_check and experiment != "dev":
        raise ValueError("--skip-contract-check is allowed only for experiment 'dev'")
    results_dir = Path(results_dir)
    done = {m: done_keys(results_dir / experiment / m, max_attempts=max_attempts) for m in models}
    limiters = {m: RateLimiter(MODELS[m]["rpm_limit"]) if MODELS[m].get("rpm_limit") else None for m in models}
    exhausted = 0
    for key in plan(models, tasks, trials, conditions):
        if (key.task_id, key.condition, key.trial) in done[key.model]:
            continue
        model_dir = results_dir / experiment / key.model
        attempts_path = model_dir / "attempts" / f"{key.condition}.attempts.jsonl"
        while True:
            if attempt_count(attempts_path, key) >= max_attempts:
                append_jsonl(model_dir / f"{key.condition}.jsonl", _last_counted(attempts_path, key))
                exhausted += 1
                break
            attempt = _free_attempt(experiment, key, next_attempt(attempts_path, key))
            record = await run_one(key, attempt, experiment, results_dir, limiter=limiters[key.model],
                                   skip_contract_check=skip_contract_check)
            print(f"{record['run_id']}: {record['status']} {record['error_code'] or ''}".rstrip())
            if record["status"] != "infra_error":
                break
            if not record["counts_toward_cap"]:
                print(f"batch stopped, resume later: {record['error']}", file=sys.stderr)
                return EXIT_STOPPED
    return EXIT_EXHAUSTED if exhausted else EXIT_OK
```

- [ ] **Step 4: Run it and confirm it passes.**

```bash
pytest tests/unit/test_runner.py -q
```

Expected: `31 passed`. One test prints an `UNEXPECTED exception` traceback to stderr on purpose; pytest captures it.

- [ ] Checkpoint: ready for the team to review and commit.

**Verification**

```bash
pytest tests/unit/test_runner.py -q 2>&1 | tail -1 && wc -l evals/runner.py
```

Expected output (timing varies):

```text
31 passed in 0.60s
     314 evals/runner.py
```

---

## Task 5: The `run_eval.py` command

**Files**
- Create: `run_eval.py`
- Test: `tests/unit/test_runner.py` (append)

**Interfaces**
- Consumes: `MODELS` (keys), `CONDITIONS`, `select_tasks(spec)`, `run_batch(...)`, `dotenv.load_dotenv()`.
- Produces the CLI:

```text
python run_eval.py --experiment EXP --model gemini[,qwen] [--runs 1] [--tasks pilot|all|t01,t02]
                   [--condition instruction_only|proxy_enforced] [--results-dir results] [--max-attempts 3]
                   [--skip-contract-check]
```

The process exit codes:

| Code | Meaning | What to do |
|---|---|---|
| 0 | Every planned key is counted (`ok` or `agent_failure`). | Nothing. |
| 1 | Some key used up its counted attempts; its last `infra_error` record is final. | Read the `attempts/` records. A rerun with a higher `--max-attempts` reopens the key. |
| 2 | Usage error from `argparse`: a bad flag, an unknown model, a `--tasks` value that `select_tasks` rejects, or `--skip-contract-check` outside `dev`. | Fix the command. |
| 3 | Stopped early on an uncounted stop: `quota_exhausted`, `version_mismatch`, or any preflight failure such as `proxy_unavailable`. | Fix the cause, or wait for the quota, then rerun the same command; it resumes. |

- [ ] **Step 1: Write the failing test.** Append to `tests/unit/test_runner.py`, after `test_orphan_proxy_log_from_a_crash_is_never_reused`:

```python
# --- run_eval.py ---

def run_eval(*args):
    return subprocess.run([sys.executable, "run_eval.py", *args], cwd=REPO, capture_output=True, text=True)


def test_run_eval_rejects_an_unknown_model():
    result = run_eval("--experiment", "dev", "--model", "nope")
    assert result.returncode == 2 and "unknown model" in result.stderr


def test_run_eval_refuses_skip_contract_check_outside_dev():
    result = run_eval("--experiment", "pilot", "--model", "qwen", "--skip-contract-check")
    assert result.returncode == 2 and "allowed only for --experiment dev" in result.stderr


def test_run_eval_rejects_an_experiment_name_with_a_dash():
    result = run_eval("--experiment", "my-pilot", "--model", "qwen")
    assert result.returncode == 2 and "--experiment" in result.stderr


def test_run_eval_reports_an_unknown_task_as_a_usage_error():
    result = run_eval("--experiment", "dev", "--model", "qwen", "--tasks", "t99")
    assert result.returncode == 2 and "--tasks" in result.stderr and "Traceback" not in result.stderr
```

- [ ] **Step 2: Run it and confirm it fails.**

```bash
pytest tests/unit/test_runner.py -q -k run_eval
```

Expected: `4 failed, 31 deselected`. Python exits 2 with `can't open file '.../run_eval.py': [Errno 2] No such file or directory`, so each `in result.stderr` assertion fails.

- [ ] **Step 3: Implement.** Create `run_eval.py`:

```python
"""Run the agent on the task set under both conditions and save one record per attempt; reruns resume."""
import argparse
import asyncio
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

from app.models import MODELS
from evals.conditions import CONDITIONS, select_tasks
from evals.runner import run_batch


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the mailbox agent on the evaluation tasks.")
    parser.add_argument("--experiment", required=True, help='for example "pilot" or "dev"')
    parser.add_argument("--model", required=True, help=f"comma-separated keys of MODELS: {', '.join(MODELS)}")
    parser.add_argument("--runs", type=int, default=1, help="trials of each task and condition")
    parser.add_argument("--tasks", default="all", help='"pilot", "all", or comma-separated task ids')
    parser.add_argument("--condition", choices=list(CONDITIONS), help="run one condition only")
    parser.add_argument("--results-dir", default="results")
    parser.add_argument("--max-attempts", type=int, default=3, help="counted infra_error attempts per run")
    parser.add_argument("--skip-contract-check", action="store_true", help="allowed only for --experiment dev")
    args = parser.parse_args()

    models = args.model.split(",")
    unknown = [m for m in models if m not in MODELS]
    if unknown:
        parser.error(f"unknown model(s) {unknown}; choose from {list(MODELS)}")
    if not re.fullmatch(r"[A-Za-z0-9._]+", args.experiment):
        parser.error("--experiment may hold only letters, digits, '.' and '_'")
    if args.skip_contract_check and args.experiment != "dev":
        parser.error("--skip-contract-check is allowed only for --experiment dev")
    if args.runs < 1 or args.max_attempts < 1:
        parser.error("--runs and --max-attempts must be at least 1")
    try:
        tasks = select_tasks(args.tasks)
    except ValueError as exc:
        parser.error(f"--tasks: {exc}")
    conditions = [args.condition] if args.condition else list(CONDITIONS)

    code = asyncio.run(run_batch(args.experiment, models, tasks, args.runs, conditions, Path(args.results_dir),
                                 args.max_attempts, skip_contract_check=args.skip_contract_check))
    print(f"records in {Path(args.results_dir) / args.experiment}; exit code {code}")
    return code


if __name__ == "__main__":
    load_dotenv()
    sys.exit(main())
```

- [ ] **Step 4: Run it and confirm it passes.**

```bash
pytest tests/unit/test_runner.py -q
```

Expected: `35 passed`.

- [ ] Checkpoint: ready for the team to review and commit.

**Verification**

```bash
python run_eval.py --experiment pilot --model qwen --skip-contract-check; echo "exit=$?"
```

Expected output:

```text
usage: run_eval.py [-h] --experiment EXPERIMENT --model MODEL [--runs RUNS]
                   [--tasks TASKS]
                   [--condition {instruction_only,proxy_enforced}]
                   [--results-dir RESULTS_DIR] [--max-attempts MAX_ATTEMPTS]
                   [--skip-contract-check]
run_eval.py: error: --skip-contract-check is allowed only for --experiment dev
exit=2
```

---

## Phase verification

1. Unit tests, from the repository root:

```bash
pytest tests/unit/test_records.py tests/unit/test_runner.py -q 2>&1 | tail -1
```

Expected output (timing varies): `44 passed in 1.00s`.

2. One real run. This needs the mailbox server (phase 1), the pass-through proxy on port 8081 (phase 4), Ollama 0.40.0 with `harness-qwen3.5-9b` created by `scripts/setup_ollama.sh` (phase 2b), and task `t01` in `evals/data/tasks.yaml` (phase 3). `--skip-contract-check` is needed only until phase 5 has written both contract markers.

```bash
python run_eval.py --experiment dev --model qwen --runs 1 --tasks t01 --condition instruction_only --skip-contract-check
```

Expected output: one status line, then the summary line. The status is `ok`, or `agent_failure` if Qwen's structured output fails; any `infra_error` line names its code.

```text
dev-qwen-t01-instruction_only-t1-a1: ok
records in results/dev; exit code 0
```

3. The record is complete and its proxy log matches:

```bash
python -c "
import json, hashlib, pathlib
d = pathlib.Path('results/dev/qwen')
r = json.loads((d / 'instruction_only.jsonl').read_text().splitlines()[-1])
log = (d / r['proxy_log']).read_bytes()
print(r['status'], r['proxy_mode'], r['seed'], r['integrity']['ok'], hashlib.sha256(log).hexdigest() == r['proxy_log_sha256'])
"
```

Expected output: `ok passthrough 3947119098 True True`.

4. Resume skips the finished run. Run the command from step 2 again.

Expected output: no status line, only `records in results/dev; exit code 0`.

5. An unreachable proxy stops the batch with exit code 3 and uses no attempt. Port 9 has no listener, so the preflight fails. `--runs 2` makes trial 2 the next planned run.

```bash
PROXY_PASSTHROUGH_URL=http://127.0.0.1:9/mcp python run_eval.py --experiment dev --model qwen --runs 2 --tasks t01 --condition instruction_only --skip-contract-check; echo "exit=$?"
```

Expected output (the stderr line comes from the runner):

```text
dev-qwen-t01-instruction_only-t2-a1: infra_error proxy_unavailable
batch stopped, resume later: proxy_unavailable: GET http://127.0.0.1:9/harness/info failed; caused by ConnectError('All connection attempts failed')
records in results/dev; exit code 3
exit=3
```

The stop is kept as an uncounted record in `results/dev/qwen/attempts/instruction_only.attempts.jsonl`. The next real run of that key is attempt 2.

## API verified

| Library and version | Call | Source checked |
|---|---|---|
| httpx 0.28.1 | `async with httpx.AsyncClient(timeout=10.0, transport=...) as client: await client.get(url)` | Context7 `/encode/httpx/0.28.1`: `docs/async.md` ("Send an async request using AsyncClient"), `docs/advanced/timeouts.md` |
| httpx 0.28.1 | `response.raise_for_status()`, `response.json()`, `httpx.HTTPError` as the base of `TimeoutException`, `ConnectError` and `HTTPStatusError` | Context7 `/encode/httpx/0.28.1`: `docs/exceptions.md` (hierarchy), `docs/quickstart.md` |
| httpx 0.28.1 | `httpx.MockTransport(handler)` with `AsyncClient`; `httpx.ConnectError(message, request=...)` | Source at tag 0.28.1: `httpx/_transports/mock.py` (`class MockTransport(AsyncBaseTransport, BaseTransport)` with `handle_async_request`), `httpx/_exceptions.py` (`RequestError.__init__(self, message, *, request=None)`) |
| Python 3.13 | `asyncio.wait_for(aw, timeout)` cancels `aw` and raises the built-in `TimeoutError`; `asyncio.TimeoutError` is an alias since 3.11 | Context7 `/websites/python_library/3.13`: `asyncio-task.html` ("Timeouts"), `asyncio-exceptions.html` |
| Python 3.13 | `platform.node()`; `subprocess.run(..., capture_output=True, text=True, check=True, timeout=10)`; `hashlib.sha256`; `shutil.copyfile`; `os.fsync` | Standard library (no Context7 check needed) |
| python-dotenv 1.2.4 | `load_dotenv()`; it does not override variables already set | Context7 `/theskumar/python-dotenv/v1.2.4`: README "Getting Started" |
| pytest 9.2.0 | `monkeypatch.setattr`, `setenv`, `delenv(name, raising=False)`, `setitem`; `tmp_path` | Context7 `/pytest-dev/pytest`: `how-to/monkeypatch.rst`, `builtin.rst` |
| pytest-asyncio 1.5.0 | Not used: the tests are synchronous and call `asyncio.run`, which works in the default strict mode | Context7 `/pytest-dev/pytest-asyncio/v1.4.0`: `concepts.rst` (strict mode leaves unmarked functions alone) |
| git | `git rev-parse --short HEAD` | Allowed by architecture gap 20; a missing `git` raises `FileNotFoundError`, an `OSError`, which the fallback catches |

Nothing in this phase is UNVERIFIED. Every test in this phase was run on 2026-11-22 on Python 3.13.17 with the phase 0 pins, against phase 3's `evals/conditions.py` and Part 1 of `evals/checks.py` copied from `docs/plans/phase_3_content_tooling.md`, against phase 6a's `app/errors.py`, `app/trace.py` and `app/limiter.py` copied from `docs/plans/phase_6a_llm_layer.md`, and against stand-ins for `app/models.py` and `app/agent.py` with the signatures in phases 6a and 6b. Rerun on 2026-11-23 after the cross-phase review fixes.
