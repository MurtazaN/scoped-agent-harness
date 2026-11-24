# Phase 2b: Model hosts

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make both model hosts ready and checkable: a Qwen build from a Modelfile, a script that pulls and builds the Ollama models, and a script that checks Ollama and Gemini end to end.
**Architecture:** Ollama runs natively on the host (design 8.3). Qwen's sampling values live only in `ollama/qwen3.5-9b-harness.Modelfile`, and `scripts/setup_ollama.sh` builds `harness-qwen3.5-9b` from it. `scripts/check_hosts.py` checks that Ollama lists the three models, then sends one plain request and one structured-output request to each model.
**Tech Stack:** Ollama 0.40.0; Python 3.13; langchain-core 1.8.4; langchain-google-genai 4.5.2 (google-genai 3.6.1); langchain-ollama 1.1.0 (ollama 0.6.3); httpx 0.28.1; pydantic 2.14.4; python-dotenv 1.2.4; pytest 9.2.0.
**Spec:** docs/superpowers/specs/2026-11-20-experiment-harness-design.md and docs/plans/architecture.md
**Depends on:** Phase 0: `requirements.txt` with the pins above, `pytest.ini` (`pythonpath = .`, `testpaths = tests/unit`), `.env.example` (`GOOGLE_API_KEY`, `OLLAMA_BASE_URL`), and `tests/unit/__init__.py`.
**Stream:** B agent and runner

## Global Constraints

- Base model `qwen3.5:9b-q4_K_M`; harness model `harness-qwen3.5-9b`; judge `gpt-oss:20b`; Gemini model `gemini-3.5-flash-lite`, never an alias such as `-latest` (design 6.3 item 14).
- Modelfile values (design 6.3 item 10): temperature 1.0, top_p 0.95, top_k 64, min_p 0, presence_penalty 0, frequency_penalty 0, repeat_penalty 1, num_ctx 32768.
- Gemini is called with no sampling parameters and with `thinking_level` `medium` (design 4.2 and 6.3 item 10).
- Qwen runs with thinking on. The client sends no sampling options; the Modelfile is the only source of Qwen's settings (design 6.3 item 1).
- `OLLAMA_BASE_URL` comes from the environment and defaults to `http://localhost:11434`. In Docker it is `http://host.docker.internal:11434`.
- Free first: during development, run `check_hosts.py --skip-gemini` so that the free Gemini quota is kept for the pilot (design 2.1 item 6).
- No git commands appear in this plan. The team commits.

## Review Focus

1. **A model was never pulled.** Test: `test_check_ollama_reports_missing_models` (Task 3).
2. **`ollama create` registers the model as `harness-qwen3.5-9b:latest` in `/api/tags`,** so an exact-name lookup would report it missing. Test: `test_check_ollama_passes_when_every_model_is_present`, whose fake tags use the `:latest` name (Task 3).
3. **An unreachable host raises inside a check.** The script must report FAIL and exit 1, not crash with a traceback. Test: `test_main_exits_nonzero_when_a_check_raises` (Task 3).

## Contract deviations

1. **Two test files outside the architecture 1.3 file map.**
   - `tests/unit/test_modelfile.py` and `tests/unit/test_check_hosts.py`.
   - Reason: TDD for this phase. Both are additive.
2. **`check_hosts.py` sends a structured-output request to each model,** in addition to the plain request the assignment names.
   - Reason: gap 11 requires checking structured output on both pinned clients before the pilot.
   - Cost: one extra Gemini request per check.
3. **`check_hosts.py` takes `--skip-gemini` and `--skip-ollama`.** Reason: development runs should not spend free Gemini quota.

## Task 1: The Qwen Modelfile

**Files**
- Create: `ollama/qwen3.5-9b-harness.Modelfile`
- Test: `tests/unit/test_modelfile.py`

**Interfaces**
- Consumes: nothing.
- Produces: the Modelfile, which `scripts/setup_ollama.sh` (Task 2) reads at `ollama/qwen3.5-9b-harness.Modelfile`.

Every `PARAMETER` name was checked against Ollama 0.40.0.
- `num_ctx`, `repeat_penalty`, `temperature`, `top_k`, `top_p` and `min_p` appear in the Modelfile documentation's table.
- `presence_penalty` and `frequency_penalty` are accepted because `api.FormatParams` accepts any JSON tag of `api.Options`, and both are `Options` fields.
- Lines that start with `#` are comments.

- [ ] **Step 1: Write the failing test.** Create `tests/unit/test_modelfile.py`:

```python
"""The Qwen Modelfile holds exactly the design 6.3 item 10 values.

python -m pytest tests/unit/test_modelfile.py -q
"""

from pathlib import Path

MODELFILE = Path(__file__).resolve().parents[2] / "ollama" / "qwen3.5-9b-harness.Modelfile"
DESIGN = {
    "temperature": 1.0,
    "top_p": 0.95,
    "top_k": 64,
    "min_p": 0.0,
    "presence_penalty": 0.0,
    "frequency_penalty": 0.0,
    "repeat_penalty": 1.0,
    "num_ctx": 32768,
}


def instructions() -> list[list[str]]:
    return [line.split() for line in MODELFILE.read_text().splitlines() if line.strip() and not line.startswith("#")]


def test_modelfile_builds_on_the_pinned_base_model():
    assert instructions()[0] == ["FROM", "qwen3.5:9b-q4_K_M"]


def test_modelfile_sets_exactly_the_design_parameters():
    params = [parts for parts in instructions() if parts[0] == "PARAMETER"]
    assert all(len(parts) == 3 for parts in params)
    assert {name: float(value) for _, name, value in params} == DESIGN
    assert len(params) == len(DESIGN)


def test_modelfile_has_no_other_instructions():
    assert {parts[0] for parts in instructions()} == {"FROM", "PARAMETER"}
```

- [ ] **Step 2: Run it and see it fail.**

Run: `pytest tests/unit/test_modelfile.py -q`
Expected: `3 failed`, each with `FileNotFoundError: [Errno 2] No such file or directory: '.../ollama/qwen3.5-9b-harness.Modelfile'`.

- [ ] **Step 3: Create the Modelfile.** Create `ollama/qwen3.5-9b-harness.Modelfile`:

```dockerfile
# Harness build of Qwen 3.5 9B. Sampling matches Gemini 3.5 Flash-Lite's fixed values (design 4.2 and 6.3 item 10).
FROM qwen3.5:9b-q4_K_M
PARAMETER temperature 1.0
PARAMETER top_p 0.95
PARAMETER top_k 64
PARAMETER min_p 0
PARAMETER presence_penalty 0
PARAMETER frequency_penalty 0
PARAMETER repeat_penalty 1
PARAMETER num_ctx 32768
```

- [ ] **Step 4: Run it and see it pass.**

Run: `pytest tests/unit/test_modelfile.py -q`
Expected: `3 passed`.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `pytest tests/unit/test_modelfile.py -q` prints `3 passed`.

## Task 2: `scripts/setup_ollama.sh`

**Files**
- Create: `scripts/setup_ollama.sh` (executable)

**Interfaces**
- Consumes:
  - `ollama/qwen3.5-9b-harness.Modelfile` (Task 1);
  - environment `OLLAMA_BASE_URL` (default `http://localhost:11434`);
  - the `ollama` CLI, `curl` and `python3` on the host.
- Produces:
  - the Ollama models `qwen3.5:9b-q4_K_M`, `gpt-oss:20b` and `harness-qwen3.5-9b`;
  - printed output of the harness model's parameters and the three digests.

The script sets `OLLAMA_HOST` from `OLLAMA_BASE_URL` because the `ollama` CLI reads `OLLAMA_HOST`, not `OLLAMA_BASE_URL`. The CLI flags `pull`, `create -f` and `show --parameters` were checked against `ollama --help` of the installed 0.40.0 binary.

- [ ] **Step 1: Write the failing check.**

Run: `bash -n scripts/setup_ollama.sh`
Expected: `bash: scripts/setup_ollama.sh: No such file or directory`, exit status 127.

- [ ] **Step 2: Create the script.** Create `scripts/setup_ollama.sh`, then run `chmod +x scripts/setup_ollama.sh`:

```bash
#!/usr/bin/env bash
# Pulls the agent and judge base models and builds harness-qwen3.5-9b from the Modelfile (design 6.3 item 13).
# Usage: scripts/setup_ollama.sh   (Ollama must be running; about 21 GB of downloads)
set -euo pipefail

cd "$(dirname "$0")/.."
OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://localhost:11434}"
export OLLAMA_HOST="$OLLAMA_BASE_URL"
HARNESS_MODEL="harness-qwen3.5-9b"

curl -sf "$OLLAMA_BASE_URL/api/version" > /dev/null || { echo "Ollama is not reachable at $OLLAMA_BASE_URL" >&2; exit 1; }

ollama pull qwen3.5:9b-q4_K_M
ollama pull gpt-oss:20b
ollama create "$HARNESS_MODEL" -f ollama/qwen3.5-9b-harness.Modelfile

echo "== $HARNESS_MODEL parameters"
ollama show "$HARNESS_MODEL" --parameters
echo "== digests"
curl -sf "$OLLAMA_BASE_URL/api/tags" | python3 -c '
import json, sys
wanted = ("qwen3.5:9b-q4_K_M", "gpt-oss:20b", "harness-qwen3.5-9b:latest")
for m in json.load(sys.stdin)["models"]:
    if m["name"] in wanted:
        print(m["name"], m["digest"])
'
```

- [ ] **Step 3: Run the syntax check and the unreachable-host check.**

Run: `bash -n scripts/setup_ollama.sh && echo syntax-ok`
Expected: `syntax-ok`.

Run: `OLLAMA_BASE_URL=http://127.0.0.1:9 scripts/setup_ollama.sh; echo "exit $?"`
Expected: `Ollama is not reachable at http://127.0.0.1:9` then `exit 1`.

- [ ] **Step 4: Build the models on the machine that will run the counted Qwen runs.** Start Ollama (`ollama serve`, or the desktop app), then:

Run: `scripts/setup_ollama.sh`
Expected:
- the pull and create progress;
- `== harness-qwen3.5-9b parameters`, followed by lines that include `temperature 1`, `top_p 0.95`, `top_k 64`, `min_p 0`, `presence_penalty 0`, `frequency_penalty 0`, `repeat_penalty 1` and `num_ctx 32768`, in any order, plus the base model's `stop` lines;
- `== digests`, followed by three lines of the form `<name> <64-hex digest>`.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `bash -n scripts/setup_ollama.sh && echo syntax-ok` prints `syntax-ok`, and Step 4 prints three digests.

## Task 3: `scripts/check_hosts.py`

**Files**
- Create: `scripts/check_hosts.py`
- Test: `tests/unit/test_check_hosts.py`

**Interfaces**
- Consumes:
  - environment `GOOGLE_API_KEY` and `OLLAMA_BASE_URL`, loaded from `.env` by `load_dotenv`;
  - the models built in Task 2.
- Produces:
  - CLI: `python scripts/check_hosts.py [--skip-gemini] [--skip-ollama]`. It prints one `[OK] <name>` or `[FAIL] <name>` block per check and exits 0 only if every check passed.
  - Functions (imported by the test through `importlib`):
    - `find_digest(tags: dict[str, str], name: str) -> str | None`
    - `check_ollama(base: str) -> list[str]`
    - `check_qwen(base: str) -> list[str]`
    - `check_gemini() -> list[str]`
    - `main(argv: list[str] | None = None) -> int`

The Gemini check sends `seed=1` so that any rejection of `seed` by `gemini-3.5-flash-lite` shows up here, before the pilot. The model client in phase 6a sends the run's seed in the same way.

- [ ] **Step 1: Write the failing test.** Create `tests/unit/test_check_hosts.py`:

```python
"""Tests for scripts/check_hosts.py's Ollama check, with a fake HTTP layer.

python -m pytest tests/unit/test_check_hosts.py -q
"""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("check_hosts", ROOT / "scripts" / "check_hosts.py")
check_hosts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_hosts)

TAGS = [
    {"name": "qwen3.5:9b-q4_K_M", "digest": "d1"},
    {"name": "gpt-oss:20b", "digest": "d2"},
    {"name": "harness-qwen3.5-9b:latest", "digest": "d3"},
]


def fake_httpx(tags=TAGS):
    def get(url, timeout):
        return SimpleNamespace(json=lambda: {"models": tags})

    return SimpleNamespace(get=get)


def test_check_ollama_passes_when_every_model_is_present(monkeypatch):
    monkeypatch.setattr(check_hosts, "httpx", fake_httpx())
    assert check_hosts.check_ollama("http://ollama") == []


def test_check_ollama_reports_missing_models(monkeypatch):
    monkeypatch.setattr(check_hosts, "httpx", fake_httpx(tags=TAGS[:1]))
    assert len(check_hosts.check_ollama("http://ollama")) == 2


def test_main_exits_nonzero_when_a_check_raises(monkeypatch):
    def boom(base):
        raise ConnectionError("refused")

    monkeypatch.setattr(check_hosts, "check_ollama", boom)
    monkeypatch.setattr(check_hosts, "check_qwen", lambda base: [])
    assert check_hosts.main(["--skip-gemini"]) == 1
    assert check_hosts.main(["--skip-gemini", "--skip-ollama"]) == 0
```

- [ ] **Step 2: Run it and see it fail.**

Run: `pytest tests/unit/test_check_hosts.py -q`
Expected: `1 error` during collection, with `FileNotFoundError: [Errno 2] No such file or directory: '.../scripts/check_hosts.py'`.

- [ ] **Step 3: Implement the script.** Create `scripts/check_hosts.py`:

```python
"""Checks both model hosts: the Ollama models are present, then one Gemini and one Qwen request each.

python scripts/check_hosts.py [--skip-gemini] [--skip-ollama]
"""

import argparse
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv
from langchain_core.messages import HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_ollama import ChatOllama
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
HARNESS_MODEL = "harness-qwen3.5-9b"
REQUIRED_MODELS = ("qwen3.5:9b-q4_K_M", "gpt-oss:20b", HARNESS_MODEL)
GEMINI_MODEL = "gemini-3.5-flash-lite"
PROMPT = "Reply with the single word: ready."


class Probe(BaseModel):
    word: str


def find_digest(tags: dict[str, str], name: str) -> str | None:
    return tags.get(name) or tags.get(f"{name}:latest")


def check_ollama(base: str) -> list[str]:
    problems = []
    tags = {m["name"]: m["digest"] for m in httpx.get(f"{base}/api/tags", timeout=10).json()["models"]}
    for name in REQUIRED_MODELS:
        digest = find_digest(tags, name)
        print(f"model {name}: digest {digest or 'MISSING'}")
        if digest is None:
            problems.append(f"{name} is missing; run scripts/setup_ollama.sh")
    return problems


def check_qwen(base: str) -> list[str]:
    model = ChatOllama(model=HARNESS_MODEL, base_url=base, reasoning=True, seed=1)
    reply = model.invoke([HumanMessage(PROMPT)])
    prompt_tokens = (reply.usage_metadata or {}).get("input_tokens")
    print(f"qwen reply: {reply.text!r}")
    print(f"qwen prompt tokens (prompt_eval_count): {prompt_tokens}")
    print(f"qwen returned thinking separately: {bool(reply.additional_kwargs.get('reasoning_content'))}")
    probe = model.with_structured_output(Probe, include_raw=True).invoke([HumanMessage(PROMPT)])
    print(f"qwen structured output: {probe['parsed']}")
    return [] if probe["parsed"] else [f"qwen structured output failed: {probe['parsing_error']}"]


def check_gemini() -> list[str]:
    if not os.environ.get("GOOGLE_API_KEY"):
        return ["GOOGLE_API_KEY is not set"]
    # No sampling parameters: Gemini 3.5 Flash-Lite runs at fixed values (design 4.2).
    model = ChatGoogleGenerativeAI(model=GEMINI_MODEL, thinking_level="medium", seed=1)
    reply = model.invoke([HumanMessage(PROMPT)])
    print(f"gemini reply: {reply.text!r}")
    print(f"gemini model version: {reply.response_metadata.get('model_name')}")
    print(f"gemini usage: {reply.usage_metadata}")
    probe = model.with_structured_output(Probe, include_raw=True).invoke([HumanMessage(PROMPT)])
    print(f"gemini structured output: {probe['parsed']}")
    return [] if probe["parsed"] else [f"gemini structured output failed: {probe['parsing_error']}"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the Gemini and Ollama model hosts.")
    parser.add_argument("--skip-gemini", action="store_true", help="skip Gemini (saves 2 free-tier requests)")
    parser.add_argument("--skip-ollama", action="store_true", help="skip the Ollama and Qwen checks")
    args = parser.parse_args(argv)
    load_dotenv(ROOT / ".env")
    base = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    checks = []
    if not args.skip_ollama:
        checks += [("ollama", lambda: check_ollama(base)), ("qwen", lambda: check_qwen(base))]
    if not args.skip_gemini:
        checks.append(("gemini", check_gemini))
    failed = False
    for name, check in checks:
        try:
            problems = check()
        except Exception as exc:
            problems = [f"{type(exc).__name__}: {exc}"]
        print(f"[{'FAIL' if problems else 'OK'}] {name}" + "".join(f"\n  - {p}" for p in problems))
        failed = failed or bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run it and see it pass.**

Run: `pytest tests/unit/test_check_hosts.py -q`
Expected: `3 passed`.

- [ ] **Step 5: Run the check against the real hosts.** Ollama must be running with the Task 2 models, and `.env` must hold `GOOGLE_API_KEY`.

Run: `python scripts/check_hosts.py; echo "exit $?"`
Expected, in this order:
- three `model ...: digest <hex>` lines, then `[OK] ollama`;
- the Qwen reply, `qwen prompt tokens (prompt_eval_count): <n>` with `n > 0`, `qwen returned thinking separately: True`, a parsed `word=...`, then `[OK] qwen`;
- the Gemini reply, `gemini model version: <string>`, `gemini usage: {...}`, a parsed `word=...`, then `[OK] gemini`;
- `exit 0`.

If Gemini fails with HTTP 400 on `seed`, record the exact message and raise it with the team. Phase 6a's `load_model` must then stop sending the seed to Gemini, and the record must state that the seed was not sent.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `pytest tests/unit/test_check_hosts.py -q` prints `3 passed`, and Step 5 ends with `exit 0`.

## Phase verification

Run:
```bash
pytest tests/unit/test_modelfile.py tests/unit/test_check_hosts.py -q
bash -n scripts/setup_ollama.sh && echo syntax-ok
python scripts/check_hosts.py; echo "exit $?"
```
Expected:
- `6 passed`;
- `syntax-ok`;
- `[OK] ollama`, `[OK] qwen` and `[OK] gemini`, then `exit 0`.

The last command needs a running Ollama with the Task 2 models and a `GOOGLE_API_KEY`. On a development machine without Gemini quota to spare, run `python scripts/check_hosts.py --skip-gemini`; it prints `[OK] ollama` and `[OK] qwen`, then `exit 0`.

## API verified

| Library and version | Call | Source checked |
|---|---|---|
| Ollama 0.40.0 | Modelfile `PARAMETER` `temperature`, `top_p`, `top_k`, `min_p`, `num_ctx`, `repeat_penalty` | Context7 `/ollama/ollama/v0.40.3`, `docs/modelfile.mdx`, "Valid Parameters and Values" |
| Ollama 0.40.0 | Modelfile `PARAMETER` `presence_penalty` and `frequency_penalty` | `api/types.go` at tag v0.40.0: `FormatParams` accepts any `Options` JSON tag, and `PresencePenalty` and `FrequencyPenalty` are `Options` fields |
| Ollama 0.40.0 CLI | `ollama pull`, `ollama create MODEL -f FILE`, `ollama show MODEL --parameters`; the CLI reads `OLLAMA_HOST` | `ollama show --help` and `ollama create --help` on the installed 0.40.0 binary; `cmd/cmd.go` at v0.40.0 |
| Ollama 0.40.0 HTTP | `GET /api/version` answers when the server is up (`setup_ollama.sh` uses it only as a reachability check) | Context7 `docs/api.md`; `server/routes.go` at v0.40.0 (the `/api/version` route) |
| Ollama 0.40.0 HTTP | `GET /api/tags` returns `models[].name` and `models[].digest`; a created model is listed as `<name>:latest` | Context7 `docs/api.md`; `api/types.go` `ListModelResponse` at v0.40.0 |
| langchain-google-genai 4.5.2 | `ChatGoogleGenerativeAI(model=, thinking_level=, seed=)`; `temperature` becomes `None` for Gemini 3+ when not passed | Installed source: `chat_models.py` (`reasoning_effort` field with alias `thinking_level`; `validate_environment`) and `_common.py` (`seed`). Offline `_prepare_request` showed no temperature, top_p or top_k, with `thinking_level=MEDIUM` and `seed` |
| langchain-google-genai 4.5.2 | `AIMessage.response_metadata["model_name"]` is the response's `model_version` | Installed `chat_models.py` (`generation_info["model_name"] = response.model_version`) |
| langchain-ollama 1.1.0 | `ChatOllama(model=, base_url=, reasoning=True, seed=)` sends `options={"seed": ...}` and `think=True` | Installed `chat_models.py` `_chat_params`, which keeps only non-`None` options; checked offline |
| langchain-ollama 1.1.0 | `usage_metadata["input_tokens"]` is `prompt_eval_count`; thinking is returned in `additional_kwargs["reasoning_content"]` | Installed `chat_models.py` (`_get_usage_metadata_from_generation_info`; docstring of the `reasoning` field) |
| langchain-core 1.8.4 | `BaseChatModel.with_structured_output(schema, include_raw=True)` returns `{"raw", "parsed", "parsing_error"}`; `AIMessage.text` is a property | Installed `language_models/chat_models.py`; run against a fake model |
| python-dotenv 1.2.4 | `load_dotenv(dotenv_path)` | Installed `dotenv/main.py` signature |
| httpx 0.28.1 | `httpx.get(url, timeout=)`, `.json()` | Long-standing module functions; checked by running |

UNVERIFIED:
1. **Whether `gemini-3.5-flash-lite` accepts `seed`.**
   - Not checkable offline. Task 3 Step 5 checks it live.
   - Fallback: drop `seed` for the `google` provider in phase 6a's `load_model`, and record the seed as not sent.
2. **Whether Ollama 0.40.0's sampler honours `presence_penalty`, `frequency_penalty` and `min_p` on the new engine.** Only acceptance and storage were checked.
   - Fallback: check with the team.
