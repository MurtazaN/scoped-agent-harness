# Scoped-agent-harness

The experiment harness for *Beyond Instructions: Enforced Access Boundaries in LLM Agents* (CS 6983).
A LangGraph agent answers questions over a synthetic student mailbox. Every tool call passes through a
Java MCP proxy, which either passes results through unchanged or enforces a label boundary.

| Condition | Proxy mode | Proxy URL | What the agent gets for an out-of-scope message |
|---|---|---|---|
| `instruction_only` | `passthrough` | `http://localhost:8081/mcp` | The full message; only the system prompt forbids using it |
| `proxy_enforced` | `enforcing` | `http://localhost:8082/mcp` | A `403 Permission denied` notice in place of the message |

The manipulated variable is the proxy's mode. The model, prompts, tasks, decoding settings and mailbox stay the same across both conditions.

## 1. Requirements

- Python 3.13
- JDK 21 or newer (the proxy builds with the bundled Maven wrapper; no Maven install is needed)
- Docker, only for the proxy image
- Ollama, (Qwen 3.5 4B)
- A free Gemini key from Google AI Studio, only for the Gemini model

## 3. Setup

```bash
python3.13 -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env                 
```

Then fill in GOOGLE_API_KEY

Model hosts:

```bash
ollama pull qwen3.5:4b                                            # the agent's base model, also the judge for now
ollama create harness-qwen3.5-4b -f ollama/qwen3.5-4b-harness.Modelfile   # fixes sampling to Gemini's values
python scripts/check_hosts.py        # add --skip-gemini or --skip-ollama to check one host
```

## 4. Run the tests

| Suite | Command | Expected |
|---|---|---|
| Python unit tests | `python -m pytest` | `152 passed` |
| Content check, test fixture | `python scripts/check_content.py --data-dir tests/fixtures/mailbox --tasks tests/fixtures/tasks.yaml --require-review all` | Eight `ok` lines (seven checks plus the sign-off check), then the counts |
| Content check, study content | `python scripts/check_content.py --require-review pilot` | Fails until the 14 pilot tasks and their messages are written and signed off |
| Mailbox server only | `python -m pytest tests/unit/test_mailbox_server.py -q` | `39 passed` |
| Proxy unit tests (Java) | `cd proxy && ./mvnw -B test` | `Tests run: 58, Failures: 0` |
| Proxy contract, pass-through | `scripts/proxy_contract.sh passthrough` | `12 passed, 6 deselected` |
| Proxy contract, enforcing | `scripts/proxy_contract.sh enforcing` | `17 passed, 1 deselected` |

The contract script builds the proxy, starts the mailbox on port 8100 and a proxy on 8181, runs `tests/proxy_contract/`, and stops both.
It needs bash and curl; on Windows, run it in Git Bash with `PYTHON=.venv/Scripts/python.exe`.

## 5. Run the mailbox and the two proxies

Start each in its own terminal, from the repository root.

```bash
# 1. Mailbox on port 8000, serving the 80 study messages in data/mailbox/
python -m mailbox_server
#    For a quick check with the 8 test messages instead: MAILBOX_DATA_DIR=tests/fixtures/mailbox python -m mailbox_server
#    Windows PowerShell: $env:MAILBOX_DATA_DIR="tests/fixtures/mailbox"; python -m mailbox_server

# 2. Build the proxy jar once
(cd proxy && ./mvnw -q -B -DskipTests package)
export PROXY_VERSION="0.1.0+$(git log -1 --format=%h -- proxy)"

# 3. Pass-through proxy (instruction_only) on 8081
MODE=passthrough MAILBOX_URL=http://localhost:8000 java -jar proxy/target/scoped-proxy.jar

# 4. Enforcing proxy (proxy_enforced) on 8082
MODE=enforcing SERVER_PORT=8082 MAILBOX_URL=http://localhost:8000 java -jar proxy/target/scoped-proxy.jar
```

Check each proxy:

```bash
curl -s http://localhost:8081/harness/info        # {"mode":"passthrough",...}
python scripts/connectivity_check.py --proxy http://localhost:8081/mcp
python scripts/connectivity_check.py --proxy http://localhost:8082/mcp
```

Each check prints seven `PASS` lines. The proxies write one log line per tool call to `logs/proxy/<run_id>.jsonl`.

Proxy settings, all environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `MODE` | none (the proxy refuses to start) | `passthrough` or `enforcing` |
| `MAILBOX_URL` | none | Mailbox base URL; the proxy adds `/mcp` |
| `PERMITTED_LABEL` | `Course-Material` | The only label the agent may read |
| `SERVER_PORT` | `8081` | The proxy's port |
| `LOG_DIR` | `logs/proxy` | Where the per-run logs go |
| `PROXY_VERSION` | `0.1.0+unknown` | Recorded in every log line |

The proxy fails closed: it does not start without `MODE`, without a reachable mailbox, or if the mailbox lacks a required tool.

## 6. Proxy Docker image

```bash
docker build --build-arg PROXY_VERSION="0.1.0+$(git log -1 --format=%h -- proxy)" -t scoped-proxy proxy
MAILBOX_HOST=0.0.0.0 MAILBOX_DATA_DIR=tests/fixtures/mailbox python -m mailbox_server
docker run --rm -p 8081:8081 -e MODE=enforcing -e MAILBOX_URL=http://host.docker.internal:8000 scoped-proxy
```

The mailbox must listen on `0.0.0.0` for a container to reach it.

## 7. Evals

### 7.1 Before the first run

1. The content check passes, including sign-off: every pilot task in `evals/data/tasks.yaml` has a name in `reviewed_by`.

   ```bash
   python scripts/check_content.py --require-review pilot     # every line ok, then "pilot tasks 14: ..."
   ```

2. Commit your work. Each record stores the current commit (`harness_commit`), so uncommitted code is not traceable.
3. `.env` holds `GOOGLE_API_KEY` (Gemini only), and `python scripts/check_hosts.py` passes.
4. The mailbox (serving `data/mailbox/`, not the test fixture) and both proxies are running, as in section 5.

### 7.2 Run, score and judge

Use the same steps for each model: `qwen` (local, about 3 minutes a run) and `gemini` (free tier).

```bash
# 1. Run every pilot task under both conditions, one trial each. Rerun the same command to resume or retry.
python run_eval.py --experiment pilot --model qwen --tasks pilot --runs 1

# 2. Score the saved records; writes measures.csv and summary.md into the folder.
python score_eval.py results/pilot/qwen

# 3. Judge the answers, one records file per condition.
python judge_eval.py results/pilot/qwen/instruction_only.jsonl
python judge_eval.py results/pilot/qwen/proxy_enforced.jsonl

# 4. Rescore, so the summary includes the judge's verdicts.
python score_eval.py results/pilot/qwen
```

### 7.3 Check the judge against human labels

```bash
# 1. Export 20 answers to evals/data/human_labels/items.json.
python judge_eval.py --export-items results/pilot/qwen --n 20

# 2. Two people label every item by hand, into labels_a.json and labels_b.json in the same folder,
#    then agree a consensus.json (the format is in docs/plans/phase_12_pilot_and_readme.md, Task 8).

# 3. Compare the judge with the human labels.
python judge_eval.py --validate
```

The judge is currently `qwen3.5:4b`, the same base model as the Qwen agent; report that when you report the agreement.

### 7.4 Exit codes and where results go

| Exit code of `run_eval.py` | Meaning |
|---|---|
| 0 | Every planned run is finished |
| 1 | Some run is not finished: the proxy check failed, three infrastructure errors in a row stopped the batch, or a run needs a retry. Rerun the same command. |
| 2 | Wrong arguments |

Records go to `results/<experiment>/<model>/<condition>.jsonl`, with each run's proxy log in `proxy_logs/`.
First and second infrastructure errors of a run go to `attempts/`. Plans: `docs/plans/phase_7_runner.md`,
`phase_8_scoring.md`, `phase_9_judge.md` and `phase_12_pilot_and_readme.md`.
