# Jetstream2 Provider Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Register four Jetstream2 models, reached through Open WebUI, and make Qwen 3.8 the runner default and gpt-oss the judge default.

**Architecture:** There is a new `"jetstream"` provider branch in `load_model`. It builds a `ChatOpenAI` client against the Open WebUI OpenAI-compatible endpoint, with a bearer key.

**Tech Stack:** `langchain-openai==1.8.5` (`ChatOpenAI`), Python 3.

**Spec:** `docs/superpowers/specs/2026-12-07-jetstream-provider-design.md`

## Global Constraints

- Do not edit anything under `tests/` (the user's instruction).
- Do not commit; the user handles git.
- Base URL default: `https://llm.jetstream-cloud.org/api`. Env vars: `JETSTREAM_BASE_URL` (optional), `JETSTREAM_API_KEY` (required for these models).
- Model IDs, verbatim: `gpt-oss-120b`, `qwen-3.8-27b`, `gemma-4-31b-it`, `muse-glimmer`.

## Review Focus

1. `JETSTREAM_API_KEY` is missing. Expect a `KeyError` naming the variable when the model loads, the same way Azure behaves.
2. Open WebUI returns a 429 or 503. Expect the existing `app.utils.retry` to handle it unchanged.
3. Open WebUI rejects `reasoning_effort` for a non-gpt-oss model. This cannot happen, because only gpt-oss sets `thinking_level`.

The smoke test in Task 1, Step 4 covers all four models live.

---

### Task 1: Jetstream provider, models, and defaults

**Files:**
- Modify: `app/models.py`: the `ModelSpec.provider` Literal, the `MODELS` dict, a new `jetstream_base_url()`, and a new branch in `load_model`
- Modify: `run_eval.py:19` (`--model`)
- Modify: `evals/judge.py:13` (`JUDGE_MODEL`)
- Modify: `.env.example`: add the Jetstream keys after the Azure block

**Interfaces:**
- Produces: `jetstream_base_url() -> str`; the `MODELS` keys listed above; `JUDGE_MODEL = "gpt-oss-120b"`.

- [ ] **Step 1: Edit `app/models.py`**
  - Add `"jetstream"` to the `ModelSpec.provider` Literal.
  - Add `JETSTREAM_URL = "https://llm.jetstream-cloud.org/api"` next to `OPENROUTER_URL`.
  - Add four `MODELS` entries, each with `provider "jetstream"`, `model_id` equal to its key, `decoding {}`, `timeout_s 600`, and `openrouter None`. For `reasoning`, `gpt-oss-120b` gets `{"thinking_level": "medium"}` and the other three get `{}`.
  - Add `jetstream_base_url() -> str`. It returns `os.environ.get("JETSTREAM_BASE_URL", JETSTREAM_URL).rstrip("/")`.
  - In `load_model`, after the azure branch, add a jetstream branch. It returns `ChatOpenAI(model=..., base_url=jetstream_base_url(), api_key=os.environ["JETSTREAM_API_KEY"], seed=seed, **effort)`, where `effort` is `{"reasoning_effort": level}` only when `spec["reasoning"].get("thinking_level")` is set.

- [ ] **Step 2: Defaults**
  - In `run_eval.py`, change `--model` from `required=True` to `default="qwen-3.8-27b"`, and keep the help text.
  - In `evals/judge.py`, set `JUDGE_MODEL = "gpt-oss-120b"`.

- [ ] **Step 3: `.env.example`**

  Add the following block after the Azure block:

  ```
  # Jetstream2 inference via Open WebUI: an API key from Settings > Account. Required for the Jetstream models.
  JETSTREAM_API_KEY=
  # Optional; defaults to the Open WebUI API.
  JETSTREAM_BASE_URL=https://llm.jetstream-cloud.org/api
  ```

- [ ] **Step 4: Live smoke test of all four models**

  Run a scratchpad script that calls `load_dotenv(".env")`, then `load_model(key, 7).ainvoke("Say ok.")` for each of the four keys, and prints `.text` and `usage_metadata`.
  Expected: four short replies, each with non-null input and output token counts.

- [ ] **Step 5: Defaults resolve**

  Run: `uv run python -c "from evals.judge import JUDGE_MODEL, load_judge; print(JUDGE_MODEL, type(load_judge()).__name__)"`
  Expected: `gpt-oss-120b ChatOpenAI`

  Run: `uv run python run_eval.py --help | grep -A1 -- --model`
  Expected: the help still lists every key.

- [ ] **Step 6: Unit suite has no new failures**

  Run: `uv run pytest -q tests/unit`
  Expected: the same 10 failures as before. They come from the user's uncommitted `qwen` → `qwen-ollama` rename, plus `test_models_has_the_four_contract_keys`, which also lists the keys. No other test should fail.
