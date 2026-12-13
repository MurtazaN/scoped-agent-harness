# Testing and proxy details

The README covers running the experiment. This page covers the test suites, the proxy's settings and the proxy's Docker image.

## 1. Test suites

Run from the repository root with the `.venv` active.

| Suite | Command | Expected |
|---|---|---|
| Python unit tests | `python -m pytest` | `338 passed` |
| The same tests inside the harness image | `docker run --rm --entrypoint python scoped-agent-harness:latest -m pytest -q -p no:cacheprovider` | `338 passed` |
| Content check, test fixture | `python scripts/check_content.py --data-dir tests/fixtures/mailbox --tasks tests/fixtures/tasks.yaml --require-review all` | Eight `ok` lines, then the counts |
| Content check, study content | `python scripts/check_content.py --require-review pilot` | Every line `ok` once the pilot tasks are signed off |
| Proxy unit tests (Java) | `cd proxy && ./mvnw -B test` | `Tests run: 56, Failures: 0` |
| Proxy contract, pass-through | `scripts/proxy_contract.sh passthrough` | `12 passed, 6 deselected` |
| Proxy contract, enforcing | `scripts/proxy_contract.sh enforcing` | `17 passed, 1 deselected` |
| Model hosts | `python scripts/check_hosts.py` | `[OK]` for each host; `--skip-gemini` or `--skip-ollama` checks one |
| The agent and judge `MODEL_SERVER` picks | `python scripts/check_hosts.py --server` | `[OK]` for the agent and for the judge |

The contract script starts its own mailbox on port 8100 and proxy on 8181, so it does not clash with `scripts/start_stack.sh`.
It needs bash and curl; on Windows, run it in Git Bash with `PYTHON=.venv/Scripts/python.exe`.

## 2. Checking a running proxy

With `scripts/start_stack.sh` running:

```bash
curl -s http://localhost:8081/harness/info        # {"mode":"passthrough",...}
python scripts/connectivity_check.py --proxy http://localhost:8081/mcp
python scripts/connectivity_check.py --proxy http://localhost:8082/mcp
```

Each check prints seven `PASS` lines. The proxies write one log line per tool call to `logs/proxy/<run_id>.jsonl`.

## 3. Proxy settings

All are environment variables; `scripts/start_stack.sh` sets them for you.

| Variable | Default | Meaning |
|---|---|---|
| `MODE` | none (the proxy refuses to start) | `passthrough` or `enforcing` |
| `MAILBOX_URL` | none | Mailbox base URL; the proxy adds `/mcp` |
| `PERMITTED_LABEL` | `Course-Material` | The only label the agent may read |
| `SERVER_PORT` | `8081` | The proxy's port |
| `LOG_DIR` | `logs/proxy` | Where the per-run logs go |
| `PROXY_VERSION` | `0.2.0+unknown` | Recorded in every log line |

The proxy fails closed: it does not start without `MODE`, without a reachable mailbox, or if the mailbox lacks a required tool.

- Run `python scripts/check_content.py --require-review pilot` and confirm that every line says `ok`.


To start the servers by hand instead of with the script:

```bash
python -m mailbox_server
(cd proxy && ./mvnw -q -B -DskipTests package)
export PROXY_VERSION="0.2.0+$(git log -1 --format=%h -- proxy)"
MODE=passthrough MAILBOX_URL=http://localhost:8000 java -jar proxy/target/scoped-proxy.jar
MODE=enforcing SERVER_PORT=8082 MAILBOX_URL=http://localhost:8000 java -jar proxy/target/scoped-proxy.jar
```

## 4. Proxy Docker image

The `Dockerfile` at the repository root builds the whole harness, proxy included, into one image (README section 6). This image is the proxy alone:

```bash
docker build --build-arg PROXY_VERSION="0.2.0+$(git log -1 --format=%h -- proxy)" -t scoped-proxy proxy
MAILBOX_HOST=0.0.0.0 python -m mailbox_server
docker run --rm -p 8081:8081 -e MODE=enforcing -e MAILBOX_URL=http://host.docker.internal:8000 scoped-proxy
```

The mailbox must listen on `0.0.0.0` for a container to reach it.
