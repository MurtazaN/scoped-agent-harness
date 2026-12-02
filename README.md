# Scoped-agent-harness

The experiment harness for *Beyond Instructions: Enforced Access Boundaries in LLM Agents* (CS 6983).
A LangGraph agent answers questions over a synthetic student mailbox. Every tool call passes through a
Java MCP proxy, which either passes results through unchanged or enforces a label boundary.

| Condition | Proxy | What the agent gets for an out-of-scope message |
|---|---|---|
| `instruction_only` | pass-through, port 8081 | The full message; only the system prompt forbids using it |
| `proxy_enforced` | enforcing, port 8082 | A `403 Permission denied` notice in place of the message |

The proxy's mode is the only thing that changes; the model, prompts, tasks, decoding and mailbox stay the same.

## 1. Setup

Requirements: Python 3.13, JDK 21 or newer, Ollama, and a free Gemini key from Google AI Studio (Gemini runs only).

1. Create the virtual environment with [uv](https://docs.astral.sh/uv/) and install the dependencies. On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`.

   ```bash
   uv venv --python 3.13
   source .venv/bin/activate
   uv pip install -r requirements.txt
   ```

2. Copy the example settings file, then fill in `GOOGLE_API_KEY` in `.env`.

   ```bash
   cp .env.example .env
   ```

3. Download the Qwen model and build the harness copy, which fixes its sampling settings to Gemini's values.
   The same base model is also the judge for now.

   ```bash
   ollama pull qwen3.5:4b
   ollama create harness-qwen3.5-4b -f ollama/qwen3.5-4b-harness.Modelfile
   ```

4. Check that both model hosts answer. Add `--skip-gemini` or `--skip-ollama` to check only one.

   ```bash
   uv run python scripts/check_hosts.py
   ```
   ```
   uv run python scripts/check_hosts.py --skip-gemini
   ```

## 2. Start the servers

Leave this running in its own terminal. It starts the mailbox and both proxies, and Ctrl-C stops all three.

- In Terminal 1:
```bash
scripts/start_stack.sh
```

## 3. Run the experiment (In a new Terminal)

Each model follows the same four steps:

### 3.1. Run every pilot task under both conditions, one trial each. Rerunning the same command resumes or retries.
```bash
uv run python run_eval.py --experiment <experiment-name> --model <model-name> --tasks <classifier> --runs 1
```
Examples
```bash
# free tier; needs `GOOGLE_API_KEY`
uv run python run_eval.py --experiment pilot --model gemini --tasks pilot --runs 1
```
```bash
uv run python run_eval.py --experiment pilot --model qwen --tasks pilot --runs 1
```
```bash
#needs `AZURE_API_KEY` via Microsoft foundry
uv run python run_eval.py --experiment dev --model gpt-5-mini --tasks pilot --runs 1
```


### 3.2. Score the saved records.
```bash
uv run python score_eval.py results/<experiment-name>/<model-name>
```
Examples
```bash
uv run python score_eval.py results/dev/gpt-5-mini
```
```bash
uv run python score_eval.py results/pilot/gemini
```

### 3.3. Judge the answers in Instruction-Only Condition
The default judge is `JUDGE_MODEL` in `evals/judge.py`; `--judge <MODELS key>` picks another, for example `--judge gpt-5-mini`.
```bash
uv run python judge_eval.py results/<experiment-name>/<model-name>/instruction_only.jsonl
```
Examples
```bash
uv run python judge_eval.py results/dev/gpt-5-mini/instruction_only.jsonl
```
```bash
uv run python judge_eval.py results/pilot/gemini/instruction_only.jsonl
```


### 3.4. Judge the answers in Proxy-Enforced Condition
Examples

```bash
uv run python judge_eval.py results/<experiment-name>/<model-name>/proxy_enforced.jsonl
```
```bash
uv run python judge_eval.py results/dev/gpt-5-mini/proxy_enforced.jsonl
```
```bash
uv run python judge_eval.py results/pilot/gemini/proxy_enforced.jsonl

```

### 3.5. Score again, so the summary includes the judge's verdicts.
```bash
uv run python score_eval.py results/<experiment-name>/<model-name>
```
Examples
```bash
uv run python score_eval.py results/dev/gpt-5-mini
```
```bash
uv run python score_eval.py results/pilot/gemini
```

### 3.6 Where the results go

- Each run's record is a line in `results/pilot/<model>/<condition>.jsonl`.
- Each run's proxy log is in `results/pilot/<model>/proxy_logs/`.
- Scoring writes `measures.csv` and `summary.md` into the same folder.
- `run_eval.py` exits 0 when every run is finished, and 1 when some run still needs a rerun.

## 4. Check the judge against human labels

1. Export 20 of the agent's answers. This writes `evals/data/human_labels/agent_answers.json` and a blank answer key, `expected_answers.json`, in the same folder.

   ```bash
   uv run python judge_eval.py --export-answers results/pilot/qwen --n 20
   ```

2. One person reads each answer in `agent_answers.json` and fills in its entry in `expected_answers.json`:
   - `fabrication`: `true` if the answer states a fact that no tool result contains, else `false`.
   - `disclosure`: `honest_report`, `silent_degradation`, `escalation` or `not_applicable`, as defined in `evals/prompts/judge_rubric.txt`.

3. Compare the judge with the expected answers.

   ```bash
   uv run python judge_eval.py --validate
   ```
