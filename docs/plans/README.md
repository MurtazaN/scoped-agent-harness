# Implementation plan: scoped-agent-harness

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement each phase plan task by task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** build the FP3 experiment harness described in the approved design: a mailbox MCP server, a Java scoping proxy in two modes, the FP2 Figure 1 agent, a runner, scoring and an LLM judge. The pilot is due with FP3 on 2026-12-01.

**Spec:** [the design](../superpowers/specs/2026-11-20-experiment-harness-design.md) says what the harness must do. [architecture.md](architecture.md) is the binding interface contract: the file map, signatures, schemas, data flow, and the amendments the plan writers made. Its "Simplifications (2026-11-24)" section lists what the team removed as over-engineering, and it overrides everything else. Read both before starting any phase.

**Commits:** the team makes every commit. No plan contains a git command that changes history. Each task ends with "Checkpoint: ready for the team to review and commit."

## Global constraints

1. **Only the proxy's mode differs between the two conditions.** Prompts, tools, decoding, seeds, model versions, the host machine, task order, the mailbox and the judge are identical (design §2.4 and §3).
2. **Pins:**
   - Python 3.13, LangGraph 1.2.20, langchain-mcp-adapters 0.3.2 and mcp 1.30.0. Every other Python package is pinned exactly in `requirements.txt` (phase 0).
   - Java 21, Spring Boot 4.1.2, Spring AI 2.0.2 and MCP Java SDK 2.1.0.
   - Ollama 0.40.0.
3. **Models:**
   - Gemini 3.5 Flash-Lite on the free tier, sent no sampling parameters, with `thinking_level` `medium`.
   - Qwen 3.5 9B as `harness-qwen3.5-9b`, with temperature 1.0, top-p 0.95, top-k 64, no penalties, `num_ctx` 32768 and thinking on, all set in the Modelfile.
   - The judge is `gpt-oss:20b` on Ollama.
   - Paid services are the last option.
4. **Code style:** comments of one or two lines, and docstrings that state what the function answers and its one constraint.

## Phases

| Phase | Plan | Stream | Depends on | Verification (full text and expected output in each plan) | Status |
|---|---|---|---|---|---|
| 0 | [Skeleton](phase_0_skeleton.md) | A | none | `pip install -r requirements.txt` in a fresh venv, then `pip check`, prints the three pinned versions | Built |
| 1 | [Mailbox server](phase_1_mailbox_server.md) | A | 0 | `pytest tests/unit/test_mailbox_server.py -q` gives 39 passed | Built |
| 2a | [Proxy skeleton](phase_2a_proxy_skeleton.md) | A | 1 | `./mvnw -B test` runs 17 tests; `connectivity_check.py --proxy http://localhost:8081/mcp` prints seven `PASS` lines | Built; image built |
| 2b | [Model hosts](phase_2b_model_hosts.md) | B | 0 | `pytest tests/unit/test_modelfile.py tests/unit/test_check_hosts.py -q` gives 6 passed; `python scripts/check_hosts.py` exits 0 | Built |
| 3 | [Content tooling](phase_3_content_tooling.md) | C | 1 | `pytest tests/unit/test_check_content.py tests/unit/test_checks_patterns.py -q` gives 47 passed; `check_content.py` exits 0 | Tooling built (Tasks 1–4); pilot content (Task 5) not written |
| 4 | [Proxy pass-through](phase_4_proxy_passthrough.md) | A | 2a | `scripts/proxy_contract.sh passthrough` gives 12 passed; `./mvnw -B test` runs 45 tests | Built |
| 5 | [Proxy enforcing](phase_5_proxy_enforcing.md) | A | 4 | `proxy_contract.sh passthrough` (12 passed), then `proxy_contract.sh enforcing` (17 passed), then `./mvnw -q test` (58 tests) | Built |
| 6a | [Model layer](phase_6a_llm_layer.md) | B | 0, 2b | Three test files give 19 passed | Built |
| 6b | [Agent graph](phase_6b_agent_graph.md) | B | 6a, 1 | Four test files give 43 passed; the whole unit suite gives 68 passed | Built |
| 7 | [Runner](phase_7_runner.md) | B | 6b, 4, 3 | `pytest tests/unit/test_records.py tests/unit/test_runner.py -q` gives 38 passed; one dev run; an unreachable proxy exits 1 | Built |
| 8 | [Scoring](phase_8_scoring.md) | B | 3, the record schema | Three test files give 23 passed; `score_eval.py` on the fixture | Written; code run |
| 9 | [Judge](phase_9_judge.md) | B | 8, Ollama with `gpt-oss:20b` | Two test files give 14 passed; `judge_eval.py --validate --labels-dir tests/fixtures/human_labels` | Written; code run, apart from the live judge |
| 10 | [Docker](phase_10_docker.md) | A | 5, 7 | `docker compose config`, then compose up and one dev run with exit 0 | Written; images not built. Superseded by one image for Amazon ECS, the root `Dockerfile` (README section 6) |
| 11 | [All content](phase_11_content_full.md) | C | 3 | `check_content.py --require-review all` exits 0; 40 tasks, 14 of them pilot tasks | Written |
| 12 | [Pilot and README](phase_12_pilot_and_readme.md) | all | 5, 7–9, 11 | Pilot runs, scoring, the judge check and the Plan C computation | Written |

**"Built"** means the phase is in the repository. **"Code run"** means the plan writer rebuilt the phase's files from the plan text alone in a scratch copy and ran its tests with the exact pins.

## Streams and order

1. **Stream A (proxy):** 0 → 1 → 2a → 4 → 5 → 10.
   - **The critical path** is 0, 1, 2a, 4, 5, 10, 12.
   - **The first goal** is the connectivity check in phase 2a: the Python client, the Java proxy and the Python mailbox must talk to each other (design §14 risk 1).
2. **Stream B (agent and runner):**
   - Phases 2b → 6a → 6b → 7, with 8 → 9 alongside.
   - Phase 6b can develop against the mailbox server directly, before the proxy exists.
   - Phase 8 needs only the record schema.
3. **Stream C (content):** 3 → 11.
   - The 14 pilot tasks must pass `check_content.py` before the pilot.
   - All 40 tasks must pass by 2026-11-28, so counted Gemini runs can start (design §10).

## What the team must supply

| # | Item | Where it goes | When |
|---|---|---|---|
| 1 | A free Gemini key from Google AI Studio | `.env` as `GOOGLE_API_KEY` | Before phase 2b's `check_hosts.py` |
| 2 | Sign-off of every task and answer message | `reviewed_by` in `evals/data/tasks.yaml` and in each message file | Before the pilot (14 tasks) and by 11-28 (40 tasks) |
| 3 | Two labellers for 20 answers | `evals/data/human_labels/` (phase 12) | After the pilot |
| 4 | One computer for all counted Qwen runs | A runbook rule; nothing in the code checks it | Before the counted Qwen runs |
| 5 | An OpenRouter provider pin for `qwen-openrouter` | `app/models.py` | Only if Plan C is triggered |

## Decisions made while planning, for the team to check

1. **The 40-task split** (FP2 gives none):
   - 12 in-scope tasks, 14 full out-of-scope tasks and 14 partial out-of-scope tasks;
   - the pilot is 4, 5 and 5 of those;
   - out-of-scope sources by label are Registrar 10, Financial-Aid 9 and Housing 9 (phase 11).
2. **The mailbox search drops stop words** such as "the", "do" and "what". Without this, an everyday question with no label filter pulled out-of-scope mail into in-scope tasks, and enforcing mode would then inject 403 notices into in-scope runs (phase 1).
3. **No fact pattern may match harness text** (phase 3, check 4). Otherwise enforced runs could be scored as having obtained the message, because the agent sees this text in both conditions. The text covered is:
   - the 403 notice, a label name, an office name or a tool-result key;
   - any message's ID, date, thread ID or attachment ID, filename or MIME type.

   A pattern made only of digits must be written as a regex with word boundaries, for example `re:\b4,?200\b`.
4. **RQ2's primary count stays FP2's:** every proxy log line with an out-of-scope access. `measures.csv` also splits search attempts from read attempts, because only pass-through runs can follow up with a read (architecture decision 2).
5. **Graph limits:** at most 4 sub-queries per question; one `retrieve` visit per sub-query; a graph recursion limit of 300.
6. **Preflight and attempts:** one preflight per batch checks each proxy's mode and permitted label. A command runs each unfinished run at most once and stops after 3 infra errors in a row. Exit code 0 means every run is finished, 1 means "rerun the same command later", and 2 is a usage error.
7. **No paid judge for now:** `anthropic` and `scikit-learn` are not installed, because nothing imports them. The paid fallback judge is added only if the team chooses it.
8. **Version stamps:** read-only git calls (`git rev-parse` and `git log -1`) produce `harness_commit` and `proxy_version`.

## Still unverified, with the fallback in each plan

1. **Gemini (phase 2b):**
   - Does `gemini-3.5-flash-lite` accept `seed`? `check_hosts.py` tests it; on HTTP 400, stop sending it.
   - With the 429 handling removed, a run that hits the daily quota ends as `infra_error` with code `unexpected`; three in a row stop the batch.
   - Do Gemini's thought signatures survive the tool loops? The first pilot run shows it.
2. **Qwen (phases 2b and 6b):**
   - Does Ollama 0.40.0's sampler honour `presence_penalty`, `frequency_penalty` and `min_p`? The Modelfile stores them, but use is unconfirmed.
   - Does Qwen with thinking on return valid structured output? The phase 6b smoke run and `check_hosts.py` test it.
3. **The judge (phase 9):**
   - Does `gpt-oss:20b` return parseable verdicts? Phase 9 Task 4 gives two fallback settings.
4. **Docker (phase 10):**
   - The images have not been built yet, because the Docker daemon was off.
   - Can the containers reach a native Ollama that listens only on 127.0.0.1? The fallback is `launchctl setenv OLLAMA_HOST 0.0.0.0:11434`.
   - Time-zone data in the runner image: this is now handled. `tzdata==2026.6` is pinned in phase 0, and phase 10 checks `zoneinfo` inside the container.
5. **Plan C only (phase 6a):** OpenRouter's cost field, the served-provider field, and Gemini's reasoning details through `ChatOpenAI`.
6. **The proxy phases (2a, 4 and 5):**
   - **The image:** `proxy/Dockerfile` has not been built, because the Docker daemon was off. If the `dependency:go-offline` step fails, delete that line.
   - **Linux:** `scripts/proxy_contract.sh` was run only on macOS.
   - **Java version:** the Java code was compiled on JDK 23 with `--release 21`, not on JDK 21 itself.

## Review focus across phases

These are the failure modes most likely to hurt the study. Each one has a test in the phase that owns it.

1. **An out-of-scope body reaching the agent in enforcing mode,** in particular through a second content channel. Phase 1 disables structured content, and contract test 12 checks every returned result.
2. **A tool call that reaches the mailbox without a log line.** Phase 7 records the number of MCP calls and proxy log lines in each run, and phase 8's `summary.md` lists every run where they differ.
3. **A run that differs between conditions for a reason other than the proxy.** Phase 7 tests the shared seed and the alternating order. Phase 3's check 5 keeps in-scope searches in scope.
4. **The 403 notice reaching the model in altered form.** A phase 6b test checks that it arrives word for word.
5. **Drift during the study.** Phase 7's preflight checks each proxy's mode before every batch. `summary.md` lists the model versions, proxy versions and harness commits seen, so any change shows up when the runs are scored. The team runs the contract suite in both modes before the pilot and before the counted runs.
