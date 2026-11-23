# Phase 0: Repository skeleton

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create the exact dependency pins, the environment example, the ignore rules, the pytest configuration and the empty Python packages that every later phase builds on.
**Architecture:** Phase 0 writes configuration and empty packages only. One `requirements.txt` serves the native virtual environment and every Docker image. Phases 1 to 9 add the modules named in architecture §1 into the packages created here.
**Tech Stack:** Python 3.13, pip 26.2, langgraph 1.2.20, langchain-mcp-adapters 0.3.2, mcp 1.30.0, pytest 9.2.0, pytest-asyncio 1.5.0 (full list in Task 1).
**Spec:** docs/superpowers/specs/2026-11-20-experiment-harness-design.md and docs/plans/architecture.md
**Depends on:** none. The only existing file it edits is `.gitignore`.
**Stream:** A proxy (architecture §4 assigns P0 to stream A; every stream consumes it).

## Global Constraints

- Python: "3.13" (design 9.3, row 1).
- LangGraph: "1.2.20" (design 9.3, row 2).
- langchain-mcp-adapters: "0.3.2", which "Requires `mcp` < 2.0" (design 9.3, row 3).
- mcp: "1.30.0", "Used by the agent, the mailbox server and the proxy tests" (design 9.3, row 4).
- Pinning: "every library is pinned exactly for the whole study" (design 3.2).
- Secrets: "API keys live only in environment variables. The repository ships a `.env.example` file, and `.env` is git-ignored" (design 3.4).
- Anti-goal 7: "An API key is committed" (design 2.4).
- Shipped results: "Saved run records and judge labels ship with the repository, so metrics can be recomputed with no model and no key" (design 8.4).
- Ignore list: "`.gitignore` excludes `W10b/`, `FP2/`, `my_paper/` and `references/`" (design 9.2).
- "Python scripts only, no notebooks" (design 3.5).

## Review Focus

1. **A transitive client drifts mid-study.** `google-genai`, `ollama` and `openai` carry the model traffic. With only the 14 direct pins, an image built on 2026-12-05 could install a newer client than the native venv used for the pilot. Task 1 pins them, and its check asserts the installed versions.
2. **A pin has no Linux wheel.** The images are Linux (arm64 on Apple silicon, x86_64 elsewhere), but the team resolves on macOS. Task 1 runs the resolver for both Linux architectures with binary wheels only.
3. **`.env` or the proxy logs get committed, or the pilot results get ignored.** Task 3 checks the exact `.gitignore` content: `.env` and `logs/` are present, and `results/` as a whole is absent.
4. **Unit tests cannot import the packages.** The verification commands of phases 1, 3, 6a, 6b, 7 and 8 call `pytest tests/unit/...`, not `python -m pytest`. Without `pythonpath = .`, the repository root is not on `sys.path`. Task 4 checks this with a throwaway test outside the repository.
5. **The architecture's P0 verification command fails.** `mcp` 1.30.0 has no `__version__` attribute (checked in the installed wheel). The phase verification uses `importlib.metadata.version` instead.

## Contract deviations

1. **`requirements.txt` adds `tzdata==2026.6` as a direct pin.** It is not in architecture §1.5. Reason: named time zones in `get_current_datetime` (phase 6b) need a time-zone database, which `python:3.13.18-slim-trixie` may lack. `zoneinfo` then raises `ZoneInfoNotFoundError`. That was checked by running with `PYTHONTZPATH` pointed at an empty path: the lookup fails without the package and succeeds with it.
2. **`requirements.txt` also pins nine transitive packages:** `langgraph-checkpoint`, `langgraph-prebuilt`, `google-genai`, `ollama`, `openai`, `httpx-sse`, `starlette`, `sse-starlette` and `uvicorn`. Architecture §1.5 lists only the direct packages. Reason: design 3.2 requires every library to be pinned exactly, and these nine carry model or MCP traffic. The versions are the ones pip itself resolves for the 14 direct pins.
3. **New file `pytest.ini`.** It is not in architecture §1.5. Reason: the `pytest tests/unit/...` verification commands in architecture §4 need the repository root on `sys.path`. `testpaths = tests/unit` keeps a bare `pytest` away from `tests/proxy_contract/`, which needs a running proxy. The file also sets `asyncio_default_fixture_loop_scope`, because pytest-asyncio 1.5.0 warns when it is unset.
4. **`.env.example` adds `PROXY_VERSION` and `HARNESS_MACHINE`** (both needed on the Docker path). Reasons:
   - `docker-compose.yml` (phase 10) passes `PROXY_VERSION` as the proxy image's build argument. Phase 10 explains how to derive it.
   - Phase 7 sets the record's `machine_id` from the SHA-256 of `HARNESS_MACHINE` when it is set, else of `platform.node()`. Inside a container `platform.node()` is a random hostname, so without a stable `HARNESS_MACHINE` every Docker batch would look like a new machine. Phase 10 makes Compose refuse to start without it.
5. **`MAILBOX_URL` in `.env.example` is a base URL with no `/mcp`:** `http://localhost:8000`. Reason: Spring AI 2.0.2 treats `connections.<name>.url` as a base URL and appends `endpoint`, which defaults to `/mcp`. A value of `http://localhost:8000/mcp` would make the proxy call `/mcp/mcp`.
6. **`.gitignore` adds `__pycache__/`, `.pytest_cache/` and `results/dev/`.** These go beyond the three entries in architecture §1.5, as this phase's assignment asks. `.env` and `.venv/` are already present and are not added again.
7. **The phase verification replaces `print(mcp.__version__)`** (architecture §4, P0) with `importlib.metadata.version("mcp")`. Reason: Review Focus item 5.
8. **`anthropic` and `scikit-learn` are not pinned,** although architecture §1.5 lists them. Reason: no phase plan imports either. A grep of every phase plan on 2026-11-23 found no `import anthropic`, `from anthropic`, `import sklearn` or `from sklearn`. The paid fallback judge (design 6.5.6) is not implemented, and phase 8 computes kappa itself. Dropping them also removes `numpy`, `scipy`, `joblib`, `narwhals` and `threadpoolctl` from every image. If the team ever adopts the paid judge, that change adds an exact `anthropic` pin here, together with its code.

---

## Task 1: Exact dependency pins

**Files**
- Create: `requirements.txt`

**Interfaces**
- Consumes: the pins in the global instructions (langgraph 1.2.20, langchain-mcp-adapters 0.3.2, mcp 1.30.0) and the package list in architecture §1.5.
- Produces: `requirements.txt`. `docker/mailbox.Dockerfile` and `docker/runner.Dockerfile` (phase 10) install it with `pip install -r requirements.txt`, and so does the native path.

- [ ] **Step 1: Create `requirements.txt` with exactly this content.**

```text
# Exact pins for the whole study. One file serves the native venv and every image.
langgraph==1.2.20
langchain-mcp-adapters==0.3.2
mcp==1.30.0
langchain-core==1.8.4
langchain-google-genai==4.5.2
langchain-ollama==1.1.0
langchain-openai==1.8.5
pydantic==2.14.4
pyyaml==6.0.4
python-dotenv==1.2.4
httpx==0.28.1
tzdata==2026.6
pytest==9.2.0
pytest-asyncio==1.5.0

# Transitive packages that carry model or MCP traffic, pinned to the versions pip resolves above.
langgraph-checkpoint==4.3.2
langgraph-prebuilt==1.1.3
google-genai==3.6.1
ollama==0.6.3
openai==3.57.0
httpx-sse==0.4.3
starlette==1.10.0
sse-starlette==3.7.1
uvicorn==0.54.0
```

Why each version (checked on PyPI on 2026-11-22 with `pip index versions <pkg>` and `https://pypi.org/pypi/<pkg>/<version>/json`):

| Package | Pin | Constraint it satisfies |
|---|---|---|
| langgraph | 1.2.20 | Fixed by the design. Needs `langchain-core>=1.4.7,<2`. |
| langchain-mcp-adapters | 0.3.2 | Fixed by the design. Needs `mcp>=1.24.0,<2.0.0` and `langchain-core>=1.3.3,<2.0.0`. |
| mcp | 1.30.0 | Fixed by the design. Newest 1.x; 2.x is excluded by the adapters. |
| langchain-core | 1.8.4 | Newest. `langchain-google-genai` 4.5.2 and `langchain-openai` 1.8.5 need `>=1.8.4`. |
| langchain-google-genai | 4.5.2 | Newest. |
| langchain-ollama | 1.1.0 | Newest. Needs `ollama>=0.6.1,<1.0.0`. |
| langchain-openai | 1.8.5 | Newest. |
| pydantic | 2.14.4 | Newest. `mcp` needs `>=2.11.0,<3`. |
| pyyaml, python-dotenv, httpx | 6.0.4, 1.2.4, 0.28.1 | Newest. `mcp` needs `httpx>=0.27.1,<1.0.0`. |
| tzdata | 2026.6 | Newest (released 2026-10-28); it has no dependencies. Phase 6b's `get_current_datetime(today_iso, timezone=None)` uses `zoneinfo` for named time zones, and `zoneinfo` falls back to this package when the system has no time-zone database, as in the slim Docker image. |
| pytest, pytest-asyncio | 9.2.0, 1.5.0 | Newest. `pytest-asyncio` needs `pytest>=8.4`. |
| the nine transitive pins | as listed | The versions pip resolves for the 14 direct pins alone on Python 3.13 (rechecked on 2026-11-23 after dropping `anthropic` and `scikit-learn`). |

- [ ] **Step 2: Run the resolver for macOS or the native platform.** Use a throwaway venv outside the repository.

```bash
python3.13 -m venv /tmp/harness-pins && /tmp/harness-pins/bin/pip install --dry-run -r requirements.txt | tail -1 | cut -c1-60
```

Expected: one line starting `Would install`, and no `ERROR` line.

- [ ] **Step 3: Run the resolver for both Linux architectures with binary wheels only.** The images use these wheels.

```bash
for a in aarch64 x86_64; do /tmp/harness-pins/bin/pip install --dry-run --ignore-installed --only-binary=:all: --platform manylinux2014_$a --platform manylinux_2_17_$a --platform manylinux_2_28_$a --platform manylinux_2_34_$a --python-version 3.13 --implementation cp --abi cp313 --abi abi3 --abi none --target /tmp/harness-pins-$a -r requirements.txt | tail -1 | cut -c1-40; done
```

Expected: two lines, each `Would install PyJWT-2.15.1 PyYAML-6.0.4`.

**Verification**

```bash
/tmp/harness-pins/bin/pip install --dry-run -r requirements.txt | tail -1 | tr ' ' '\n' | grep -cE '^(langgraph|langgraph-checkpoint|langgraph-prebuilt|langchain-mcp-adapters|mcp|langchain-core|langchain-google-genai|langchain-ollama|langchain-openai|pydantic|PyYAML|python-dotenv|httpx|tzdata|google-genai|ollama|openai|httpx-sse|starlette|sse-starlette|uvicorn)-[0-9]'
```

Expected output: `21`. These are the 23 pinned names minus `pytest` and `pytest-asyncio`, whose wheel names the pattern does not list.

Checkpoint: ready for the team to review and commit.

---

## Task 2: Environment example

**Files**
- Create: `.env.example`

**Interfaces**
- Consumes: the key list in architecture §1.5 and design 8.4.
- Produces: `.env.example`. The team copies it to `.env`. `run_eval.py`, `judge_eval.py` and the scripts load `.env` with `python-dotenv`. Compose reads it for interpolation and for the runner's `env_file` (phase 10).

- [ ] **Step 1: Create `.env.example` with exactly this content.**

```text
# Copy to .env and fill in the keys you use. Never commit .env.
# Gemini on the free tier (Plan A): a free key from Google AI Studio. Required for --model gemini.
GOOGLE_API_KEY=
# OpenRouter: only if a model moves to Plan C.
OPENROUTER_API_KEY=
# Anthropic: unused unless the team adds the paid fallback judge (not implemented).
ANTHROPIC_API_KEY=
# Ollama on the host. Compose overrides this inside the runner container.
OLLAMA_BASE_URL=http://localhost:11434
# Mailbox base URL for a natively started proxy. The proxy appends /mcp itself.
MAILBOX_URL=http://localhost:8000
# Proxy for the instruction_only condition. Compose overrides this inside the runner container.
PROXY_PASSTHROUGH_URL=http://localhost:8081/mcp
# Proxy for the proxy_enforced condition. Compose overrides this inside the runner container.
PROXY_ENFORCING_URL=http://localhost:8082/mcp
# Where the proxies write <run_id>.jsonl; the runner copies each run's log from here.
PROXY_LOG_DIR=logs/proxy
# Docker only: the commit recorded as harness_commit (native runs read it from git).
HARNESS_COMMIT=
# Docker only: the proxy build version, 0.1.0+<hash of the last commit that changed proxy/>.
PROXY_VERSION=
# Docker runs need this: any stable name for this computer, for example team-m1pro (hashed into machine_id).
HARNESS_MACHINE=
```

**Verification**

```bash
grep -E '^[A-Z_]+=' .env.example | cut -d= -f1 | tr '\n' ' '; echo; grep -cE '^[A-Z_]+=.+' .env.example
```

Expected output:

```text
GOOGLE_API_KEY OPENROUTER_API_KEY ANTHROPIC_API_KEY OLLAMA_BASE_URL MAILBOX_URL PROXY_PASSTHROUGH_URL PROXY_ENFORCING_URL PROXY_LOG_DIR HARNESS_COMMIT PROXY_VERSION HARNESS_MACHINE
5
```

The `5` confirms that only the five non-secret defaults have values and every key line is empty.

Checkpoint: ready for the team to review and commit.

---

## Task 3: Ignore rules

**Files**
- Modify: `.gitignore`

**Interfaces**
- Consumes: the current `.gitignore`. It has seven lines, `W10b/`, `FP2/`, `my_paper/`, `references/`, an empty line, `.env`, `.venv/`, and a final line `venv/` with no trailing newline.
- Produces: ignore rules for secrets, runtime logs, build output, caches and development results. `results/pilot/`, `results/proxy_contract/` and `evals/data/human_labels/` stay tracked.

- [ ] **Step 1: Edit `.gitignore`.** The anchor is the last line, `venv/`, which has no trailing newline. Keep every existing line unchanged. After `venv/`, add a newline and then these five lines, ending with a trailing newline:

```text
logs/
proxy/target/
__pycache__/
.pytest_cache/
results/dev/
```

- [ ] **Step 2: Confirm that `results/` itself is not ignored.** The design ships the pilot records. Only `results/dev/`, which holds the development runs of phases 7 and 10, is ignored.

**Verification**

```bash
cat .gitignore; echo "---"; grep -cxF -e '.env' -e 'logs/' -e 'proxy/target/' -e '__pycache__/' -e '.pytest_cache/' -e '.venv/' -e 'results/dev/' -e 'W10b/' -e 'FP2/' -e 'my_paper/' -e 'references/' .gitignore; grep -cxF 'results/' .gitignore
```

Expected output:

```text
W10b/
FP2/
my_paper/
references/

.env
.venv/
venv/
logs/
proxy/target/
__pycache__/
.pytest_cache/
results/dev/
---
11
0
```

Checkpoint: ready for the team to review and commit.

---

## Task 4: Package skeleton and pytest configuration

**Files**
- Create: `app/__init__.py` (empty)
- Create: `evals/__init__.py` (empty)
- Create: `mailbox_server/__init__.py` (empty)
- Create: `tests/unit/__init__.py` (empty)
- Create: `pytest.ini`

**Interfaces**
- Consumes: nothing.
- Produces:
  - the importable packages `app`, `evals` and `mailbox_server`, which phases 1 to 9 fill;
  - the directory `tests/unit/`, which receives the unit tests named in architecture §1.3;
  - the pytest settings every `pytest tests/unit/...` verification command relies on.

- [ ] **Step 1: Create the four empty files.**

```bash
mkdir -p app evals mailbox_server tests/unit && touch app/__init__.py evals/__init__.py mailbox_server/__init__.py tests/unit/__init__.py
```

- [ ] **Step 2: Create `pytest.ini` with exactly this content.**

```ini
[pytest]
pythonpath = .
testpaths = tests/unit
asyncio_default_fixture_loop_scope = function
```

- [ ] **Step 3: Confirm that each `__init__.py` is empty.**

```bash
wc -c app/__init__.py evals/__init__.py mailbox_server/__init__.py tests/unit/__init__.py | tail -1
```

Expected: `       0 total`.

**Verification.** This needs the `.venv` from the phase verification. Run it after step 1 of the phase verification, or create the venv first.

```bash
mkdir -p /tmp/harness-skel && printf 'import app, evals, mailbox_server\n\n\ndef test_skeleton_imports():\n    assert app.__file__ and evals.__file__ and mailbox_server.__file__\n' > /tmp/harness-skel/test_skeleton_imports.py && .venv/bin/pytest -c pytest.ini -q -p no:cacheprovider /tmp/harness-skel/test_skeleton_imports.py | tail -1; .venv/bin/pytest --co -q | tail -1; echo "exit=$?"
```

Expected output (timings vary):

```text
1 passed in 0.01s
no tests collected in 0.00s
exit=0
```

The test sits outside the repository, so it passes only if `pythonpath = .` puts the repository root on `sys.path`. The second command shows that `pytest` with no arguments collects only `tests/unit`, which is empty for now. `exit=0` is the exit status of `tail`; pytest itself exits 5 when it collects no tests.

Checkpoint: ready for the team to review and commit.

---

## Phase verification

Run from the repository root.

```bash
python3.13 -m venv .venv && .venv/bin/pip install -q -r requirements.txt && .venv/bin/pip check && .venv/bin/python -c "import importlib.metadata as m, langgraph, mcp, langchain_mcp_adapters; print(m.version('langgraph'), m.version('mcp'), m.version('langchain-mcp-adapters'))"
```

Expected output:

```text
No broken requirements found.
1.2.20 1.30.0 0.3.2
```

```bash
.venv/bin/python -c "import langchain_google_genai, langchain_ollama, langchain_openai, yaml, dotenv, httpx, zoneinfo; from mcp.server.fastmcp import FastMCP; from langchain_mcp_adapters.client import MultiServerMCPClient; zoneinfo.ZoneInfo('America/New_York'); print('imports ok')"
```

Expected output: `imports ok`.

```bash
.venv/bin/pip freeze | grep -E '^(google-genai|ollama|openai|langgraph-prebuilt|langgraph-checkpoint|tzdata)=='
```

Expected output:

```text
google-genai==3.6.1
langgraph-checkpoint==4.3.2
langgraph-prebuilt==1.1.3
ollama==0.6.3
openai==3.57.0
tzdata==2026.6
```

Then rerun the Task 3 and Task 4 verification commands and compare their output with the expected output there.

These checks were last run on 2026-11-23 with the final pins: macOS arm64 with Python 3.13.17 and pip 26.2.2, in a scratch venv outside the repository. Each produced the expected output above.

## API verified

| Tool and version | Feature | Source checked |
|---|---|---|
| pip 26.2.2 | `pip index versions <pkg>` lists released versions | pip docs (Context7 `/websites/pip_pypa_io_en_stable`, "pip index versions"); run locally on 2026-11-22 |
| pip 26.2.2 / 26.3 | `pip install --dry-run` prints `Would install ...` without installing | pip docs (Context7, "--dry-run"); run locally |
| pip 26.3 | `--only-binary=:all:`, repeated `--platform`, `--python-version`, `--implementation`, `--abi` and `--target` with `--dry-run` | Run locally for `aarch64` and `x86_64`; both printed `Would install` |
| PyPI JSON API | `requires_dist` and upload dates per version | `https://pypi.org/pypi/<pkg>/<version>/json`, fetched 2026-11-22 |
| mcp 1.30.0 | No `__version__` attribute; `importlib.metadata.version("mcp")` returns `1.30.0` | Installed wheel, checked with `hasattr(mcp, "__version__")` → `False` |
| pip 26.2.2 | `pip check` prints `No broken requirements found.` | Run locally on 2026-11-23 after a fresh full install of the final 23 pins; `anthropic`, `scikit-learn`, `numpy` and `scipy` were absent from `pip freeze` |
| tzdata 2026.6, Python 3.13 `zoneinfo` | `zoneinfo.ZoneInfo('America/New_York')` uses the `tzdata` package when the system database is absent | PyPI `https://pypi.org/pypi/tzdata/json` (2026.6, uploaded 2026-10-28, no `requires_dist`). Run locally with `PYTHONTZPATH=/nonexistent`: `ZoneInfoNotFoundError` without the package, `America/New_York` with it. |
| pytest 9.2.0 | `pythonpath` and `testpaths` ini options in a `[pytest]` section of `pytest.ini` | pytest docs (Context7 `/pytest-dev/pytest/9.2.0`, reference "pythonpath" and "testpaths"); run locally |
| pytest-asyncio 1.5.0 | `asyncio_default_fixture_loop_scope = function` silences the unset-scope deprecation warning | The warning text printed by pytest-asyncio 1.5.0, which lists `function` as valid; rerun locally with no warning |
| Spring AI 2.0.2 | `spring.ai.mcp.client.streamable-http.connections.[name].url` is a base URL; `endpoint` defaults to `/mcp` | Spring AI docs (Context7 `/spring-projects/spring-ai/v2.0.2`, "Streamable Http Transport Properties") |

Nothing in this phase is UNVERIFIED.
