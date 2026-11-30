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

```bash
python3.13 -m venv .venv
source .venv/bin/activate              # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env                   # then fill in GOOGLE_API_KEY

ollama pull qwen3.5:4b                 # the Qwen agent's base model, also the judge for now
ollama create harness-qwen3.5-4b -f ollama/qwen3.5-4b-harness.Modelfile
python scripts/check_hosts.py          # checks Gemini and Ollama
```

## 2. Start the servers

Leave this running in its own terminal. It starts the mailbox and both proxies; Ctrl-C stops all three.

```bash
scripts/start_stack.sh
```

## 3. Run the experiment

Before the first run, sign off every pilot task (`reviewed_by` in `evals/data/tasks.yaml`), check that
`python scripts/check_content.py --require-review pilot` passes, and commit, because each record stores the commit.

```bash
# Run every pilot task under both conditions, one trial each. Rerun the same command to resume or retry.
python run_eval.py --experiment pilot --model qwen --tasks pilot --runs 1

# Score, judge both conditions, then score again so the summary includes the judge's verdicts.
python score_eval.py results/pilot/qwen
python judge_eval.py results/pilot/qwen/instruction_only.jsonl
python judge_eval.py results/pilot/qwen/proxy_enforced.jsonl
python score_eval.py results/pilot/qwen
```

For Gemini, use `--model gemini` and `results/pilot/gemini`. A Qwen run takes about 3 minutes on an M1 Pro.

Results go to `results/<experiment>/<model>/`: one `<condition>.jsonl` record per run, each run's proxy log in
`proxy_logs/`, and `measures.csv` and `summary.md` from scoring. `run_eval.py` exits 0 when every run is finished and 1
when some run still needs a rerun.

## 4. Check the judge against human labels

```bash
python judge_eval.py --export-items results/pilot/qwen --n 20   # writes evals/data/human_labels/items.json
# Two people label each item in labels_a.json and labels_b.json, then agree a consensus.json in the same folder.
python judge_eval.py --validate
```

The judge is currently `qwen3.5:4b`, the same base model as the Qwen agent.

## 5. More

- Tests, proxy settings and the Docker image: `docs/testing.md`.
- Design: `docs/superpowers/specs/2026-11-20-experiment-harness-design.md`. Plans: `docs/plans/README.md`.
