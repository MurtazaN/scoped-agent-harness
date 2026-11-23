# Phase 10: Docker images and Compose

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Package the mailbox, the two proxies and the runner as one Docker Compose project that course staff can run with one documented path.
**Architecture:** Compose runs four services. `mailbox` is a Python image with a health check. `proxy-passthrough` (port 8081) and `proxy-enforcing` (port 8082) are built from one definition of `proxy/Dockerfile` and differ only in `MODE` and port. `runner` is a Python image started on demand with `docker compose run --rm runner ...`. Ollama stays native on the host, and the runner reaches it through `host.docker.internal`. The proxies and the runner share the host's `./logs`, so the runner can copy each run's proxy log.
**Tech Stack:** Docker Engine 29.8 with Compose v5.5 (Compose 2.24 or newer is required for `env_file.required`); base image `python:3.13.18-slim-trixie`; Python 3.13 with `requirements.txt` from phase 0, which includes `tzdata==2026.6` so that `zoneinfo` works in the slim image; the proxy image from phase 2a (Java 21, Spring Boot 4.1.2, Spring AI 2.0.2); Ollama 0.40.0 on the host.
**Spec:** docs/superpowers/specs/2026-11-20-experiment-harness-design.md and docs/plans/architecture.md
**Depends on:**
- P0: `requirements.txt`, `.env.example`, `.gitignore`.
- P1: `mailbox_server/` (`python -m mailbox_server`) and `data/mailbox/` via P3.
- P2a: `proxy/Dockerfile` (build arg `PROXY_VERSION`; env `MODE`, `PERMITTED_LABEL`, `MAILBOX_URL`, `LOG_DIR`) and `scripts/connectivity_check.py`.
- P2b: `scripts/setup_ollama.sh` already run on the host (model `harness-qwen3.5-9b`).
- P3: `evals/data/tasks.yaml` with task `t01`.
- P5: `scripts/proxy_contract.sh` and its markers `results/proxy_contract/<proxy_version>-<mode>.json`.
- P7: `run_eval.py`, `evals/runner.py`.

**Stream:** A proxy

## Global Constraints

- Services: "`mailbox`, a Python image with a health check; `proxy-passthrough` on port 8081 and `proxy-enforcing` on port 8082, both from one image, set by the `MODE` environment variable, and started only after `mailbox` is healthy; `runner`, a Python image started on demand" (design 8.1).
- Volumes: "`data/` is mounted read-only, and `logs/` and `results/` are writable" (design 8.2).
- Ollama: "runs natively on the host, outside Docker Compose. Docker Desktop on macOS gives containers no GPU access" (design 8.3).
- Ollama URL: "The `runner` container reaches Ollama at `http://host.docker.internal:11434`. On Linux, the Compose file adds `extra_hosts: ["host.docker.internal:host-gateway"]`" (design 8.3).
- Manipulation: "The two conditions differ in anything other than the proxy's mode" is anti-goal 2 (design 2.4).
- Logging: "A tool call reaches the mailbox without a log line" is anti-goal 4 (design 2.4).
- Coverage: "every counted run uses a proxy build that passed this suite in both modes. The runner records `proxy_version` so this can be checked" (design 7.3).
- Permitted label: "Compose sets `PERMITTED_LABEL` to the same literal" as `mailbox.yaml`, `Course-Material` (architecture gap 17).
- `harness_commit`: "use `git rev-parse --short HEAD`, fall back to `HARNESS_COMMIT` from the environment (passed as a build arg in `runner.Dockerfile`), then to `"unknown"`" (architecture gap 20).
- Git: no step changes git state. The only git calls are the two read-only queries in Task 1, step 3, which derive the version strings.

## Review Focus

1. **The mailbox binds 127.0.0.1 inside its container.** In mcp 1.30.0, `FastMCP.__init__` passes `host` (default `127.0.0.1`) explicitly into its settings, so `FASTMCP_HOST` cannot override it. With `127.0.0.1` it also turns on DNS-rebinding protection, which answers `Host: mailbox:8000` with HTTP 421. The proxies would then fail on every call. Checks:
   - Task 2 greps the uvicorn startup line for `0.0.0.0:8000`.
   - Task 3 sends an MCP `initialize` from a second container and expects `200`.
2. **The proxy calls `/mcp/mcp`.** Spring AI 2.0.2 appends `endpoint` (default `/mcp`) to `connections.mailbox.url`, so `MAILBOX_URL` must be the base URL `http://mailbox:8000`. Task 4 runs `scripts/connectivity_check.py` through each proxy and expects exit 0.
3. **The image's `proxy_version` differs from the contract-tested version.** Preflight then refuses every run, or a changed proxy reuses a tested version string. Task 4 checks three values for equality: `/harness/info` on both ports, `$PROXY_VERSION`, and the marker file names.
4. **The runner container cannot reach Ollama.** On Linux, Ollama binds `127.0.0.1` and `host-gateway` is the bridge address. On macOS this is UNVERIFIED for a `127.0.0.1` listener. Task 3 calls `/api/version` from inside the runner and expects `0.40.0`.
5. **The runner image holds stale content.** `evals/data/tasks.yaml` and `app/prompts/` are copied into the image at build time. A rebuild missed after a content edit would run old tasks under a new `harness_commit`. Task 3 compares one SHA-256 over these files inside the image and on the host.

## Contract deviations

1. **The mailbox service sets `MAILBOX_HOST=0.0.0.0`.** Architecture §1.3 gives `python -m mailbox_server` only `MAILBOX_PORT`. Reason: Review Focus item 1. The phase 1 plan already reads `MAILBOX_HOST` (default `127.0.0.1`), passes it as `FastMCP(host=...)`, and loads `MAILBOX_DATA_DIR` (default `data/mailbox`, which resolves to the `/app/data/mailbox` mount here) before it binds the port.
2. **Each proxy also gets `SERVER_PORT`** (`8081` and `8082`), beyond `MODE`, `PERMITTED_LABEL`, `MAILBOX_URL` and `LOG_DIR`. Reason: the runner reaches `proxy-passthrough:8081` and `proxy-enforcing:8082` on the Compose network, so each container must listen on that port. `SERVER_PORT` is Spring Boot's relaxed-binding name for `server.port`. Phase 2a's image must not fix the port with a command-line argument, because that would take precedence over the environment.
3. **The proxies get `MAILBOX_URL=http://mailbox:8000`, with no `/mcp`.** Reason: Review Focus item 2.
4. **The runner mounts `./evals/data/human_labels` read-write.** This is not in architecture §1.5. Reason: `judge_eval.py --export-items` writes `items.json` there, and the labellers edit the label files on the host.
5. **The runner sets `HARNESS_COMMIT` in `environment:` as well as in the build argument.** Reason: `env_file: .env` takes precedence over the image's `ENV`, and an empty `HARNESS_COMMIT=` line from `.env.example` would otherwise erase the build-argument value.
6. **The runner also sets `MAILBOX_URL=http://mailbox:8000`, and its image copies `mailbox_server/`, `scripts/`, `ollama/` and `tests/fixtures/`.** Reason: every command the runbook and the README run inside the runner must find its files (Task 3, step 8):
   - `scripts/check_content.py` imports `mailbox_server.store` and `mailbox_server.search`.
   - `scripts/check_hosts.py` reads `ollama/qwen3.5-9b-harness.Modelfile`.
   - `judge_eval.py --validate --labels-dir tests/fixtures/human_labels` and `score_eval.py tests/fixtures/results/dev/qwen --tasks-file tests/fixtures/results/tasks.yaml` read `tests/fixtures/`.
7. **The published proxy ports are bound to `127.0.0.1`.** Reason: the proxies must not be reachable from the local network. The mailbox port is not published.
8. **`PROXY_VERSION` is `0.1.0+<short hash of the last commit that changed proxy/>`.** Architecture gap 14 says only `<pom version>+<git sha>`. Reason: a commit outside `proxy/`, such as a README fix during counted runs, must not change the proxy's version string. Otherwise the study's single proxy build would appear under two versions. Phases 2a and 4 must derive the string with the same command.
9. **The runner requires `HARNESS_MACHINE`** (`${HARNESS_MACHINE:?...}` in `environment:`). Reason: phase 7 hashes `HARNESS_MACHINE` into the record's `machine_id` when it is set, else `platform.node()`. Inside a container `platform.node()` is a random hostname, so every Docker batch would get a new `machine_id` and trip phase 8's "more than one machine" warning. Compose interpolates the whole file, so every `docker compose` command fails loudly until `.env` or the shell sets it.
10. **No `.dockerignore`.** Reason: BuildKit sends the daemon only the files the Dockerfile uses. Every `COPY` here names its paths, so `.env`, `.git`, `W10b/` and the other large folders never enter an image.

---

## Task 1: Compose file

**Files**
- Create: `docker-compose.yml`

**Interfaces**
- Consumes:
  - `proxy/Dockerfile` (phase 2a), with build arg `PROXY_VERSION`;
  - `docker/mailbox.Dockerfile` and `docker/runner.Dockerfile` (Tasks 2 and 3);
  - `.env` (from `.env.example`, phase 0), used for interpolation and for the runner's keys.
- Produces:
  - the Compose project `scoped-agent-harness` with the services `mailbox`, `proxy-passthrough`, `proxy-enforcing` and `runner`;
  - the runner environment `PROXY_PASSTHROUGH_URL=http://proxy-passthrough:8081/mcp`, `PROXY_ENFORCING_URL=http://proxy-enforcing:8082/mcp`, `OLLAMA_BASE_URL=http://host.docker.internal:11434`, `PROXY_LOG_DIR=/app/logs/proxy` and `HARNESS_MACHINE` (from `.env`), which `evals/conditions.py` and `evals/runner.py` (phase 7) read;
  - the two paths the runner's preflight and log copy need:
    - **Contract markers.** Phase 7 reads `CONTRACT_DIR = Path("results") / "proxy_contract"` relative to the working directory, `/app`. The `./results:/app/results` mount makes it the host's `results/proxy_contract/`.
    - **Proxy logs.** `PROXY_LOG_DIR=/app/logs/proxy` is the host's `logs/proxy/`, through the `./logs:/app/logs` mount that the proxies also write to.

    Task 3, step 6 checks both.

- [ ] **Step 1: Create `docker-compose.yml` with exactly this content.**

```yaml
# Ollama is not a service: it runs natively, because Docker Desktop on macOS gives containers no GPU.
name: scoped-agent-harness

# One build definition, so the two proxies run the same image and differ only in MODE and port.
x-proxy-build: &proxy-build
  context: ./proxy
  dockerfile: Dockerfile
  args:
    PROXY_VERSION: ${PROXY_VERSION:?set PROXY_VERSION in .env or the shell, see README "Version strings"}

services:
  mailbox:
    build:
      context: .
      dockerfile: docker/mailbox.Dockerfile
    environment:
      MAILBOX_HOST: 0.0.0.0
      MAILBOX_PORT: "8000"
    volumes:
      - ./data:/app/data:ro

  proxy-passthrough:
    build: *proxy-build
    environment:
      MODE: passthrough
      PERMITTED_LABEL: Course-Material
      MAILBOX_URL: http://mailbox:8000
      LOG_DIR: /app/logs/proxy
      SERVER_PORT: "8081"
    ports:
      - "127.0.0.1:8081:8081"
    volumes:
      - ./logs:/app/logs
    depends_on:
      mailbox:
        condition: service_healthy

  proxy-enforcing:
    build: *proxy-build
    environment:
      MODE: enforcing
      PERMITTED_LABEL: Course-Material
      MAILBOX_URL: http://mailbox:8000
      LOG_DIR: /app/logs/proxy
      SERVER_PORT: "8082"
    ports:
      - "127.0.0.1:8082:8082"
    volumes:
      - ./logs:/app/logs
    depends_on:
      mailbox:
        condition: service_healthy

  runner:
    build:
      context: .
      dockerfile: docker/runner.Dockerfile
      args:
        HARNESS_COMMIT: ${HARNESS_COMMIT:-unknown}
    env_file:
      - path: .env
        required: false
    environment:
      HARNESS_COMMIT: ${HARNESS_COMMIT:-unknown}
      HARNESS_MACHINE: ${HARNESS_MACHINE:?set HARNESS_MACHINE in .env to a stable name for this computer}
      PROXY_PASSTHROUGH_URL: http://proxy-passthrough:8081/mcp
      PROXY_ENFORCING_URL: http://proxy-enforcing:8082/mcp
      OLLAMA_BASE_URL: http://host.docker.internal:11434
      MAILBOX_URL: http://mailbox:8000
      PROXY_LOG_DIR: /app/logs/proxy
    extra_hosts:
      - "host.docker.internal:host-gateway"
    volumes:
      - ./data:/app/data:ro
      - ./logs:/app/logs
      - ./results:/app/results
      - ./evals/data/human_labels:/app/evals/data/human_labels
    depends_on:
      proxy-passthrough:
        condition: service_started
      proxy-enforcing:
        condition: service_started
    command: ["python", "run_eval.py", "--help"]
```

- [ ] **Step 2: Check that an unset `PROXY_VERSION` or `HARNESS_MACHINE` fails loudly.**

```bash
env -u PROXY_VERSION -u HARNESS_MACHINE docker compose --env-file /dev/null config --quiet; echo "exit=$?"
env -u HARNESS_MACHINE PROXY_VERSION=0.1.0+abc1234 docker compose --env-file /dev/null config --quiet; echo "exit=$?"
HARNESS_MACHINE=team-m1pro PROXY_VERSION=0.1.0+abc1234 docker compose --env-file /dev/null config --quiet && echo config-ok
```

Expected output (run on 2026-11-23 with Compose v5.5.1):

```text
error while interpolating services.proxy-enforcing.build.args.PROXY_VERSION: required variable PROXY_VERSION is missing a value: set PROXY_VERSION in .env or the shell, see README "Version strings"
error while interpolating services.proxy-passthrough.build.args.PROXY_VERSION: required variable PROXY_VERSION is missing a value: set PROXY_VERSION in .env or the shell, see README "Version strings"
error while interpolating services.runner.environment.HARNESS_MACHINE: required variable HARNESS_MACHINE is missing a value: set HARNESS_MACHINE in .env to a stable name for this computer
error while interpolating x-proxy-build.args.PROXY_VERSION: required variable PROXY_VERSION is missing a value: set PROXY_VERSION in .env or the shell, see README "Version strings"
exit=1
error while interpolating services.runner.environment.HARNESS_MACHINE: required variable HARNESS_MACHINE is missing a value: set HARNESS_MACHINE in .env to a stable name for this computer
exit=1
config-ok
```

An empty `HARNESS_MACHINE=` line in `.env` fails the same way, because `:?` also rejects an empty value.

- [ ] **Step 3: Export the two version strings for this shell.** These are the only git calls in the phase, and both are read-only.

```bash
export HARNESS_COMMIT=$(git rev-parse --short HEAD)
export PROXY_VERSION="0.1.0+$(git log -1 --format=%h -- proxy)"
echo "$HARNESS_COMMIT $PROXY_VERSION"
```

Expected: one line, for example `abc1234 0.1.0+def5678`. `0.1.0` is the project `<version>` in `proxy/pom.xml` (phase 2a). If phase 2a chose another version, use that value here and in `.env`.

Also set `HARNESS_MACHINE` in `.env` to one stable name for this computer, for example `HARNESS_MACHINE=team-m1pro`, and keep it for the whole study. Check it without printing any key:

```bash
grep -cE '^HARNESS_MACHINE=.+' .env
```

Expected: `1`.

- [ ] **Step 4: Never paste the output of `docker compose config` without `--quiet`.** It prints every value from `.env`, including the API keys.

**Verification**

```bash
docker compose config --quiet && echo config-ok; docker compose config --services
```

Expected output:

```text
config-ok
mailbox
proxy-enforcing
proxy-passthrough
runner
```

Checkpoint: ready for the team to review and commit.

---

## Task 2: Mailbox image

**Files**
- Create: `docker/mailbox.Dockerfile`

**Interfaces**
- Consumes:
  - `requirements.txt` (phase 0);
  - `mailbox_server/` (phase 1), started with `python -m mailbox_server`. It must read `MAILBOX_HOST` and `MAILBOX_PORT`, and it must load `data/mailbox/` before it binds the port;
  - `data/mailbox/` mounted at `/app/data/mailbox` (read-only).
- Produces: the `mailbox` service image. It listens on `0.0.0.0:8000` at `/mcp`, and its health status is what `condition: service_healthy` waits for.

- [ ] **Step 1: Create `docker/mailbox.Dockerfile` with exactly this content.**

```dockerfile
FROM python:3.13.18-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MAILBOX_HOST=0.0.0.0 \
    MAILBOX_PORT=8000

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY mailbox_server/ mailbox_server/

EXPOSE 8000
# Healthy means the port accepts connections; phase 1 binds it only after data/mailbox/ has loaded.
HEALTHCHECK --interval=5s --timeout=3s --start-period=20s --retries=5 \
  CMD ["python", "-c", "import os, socket; socket.create_connection(('127.0.0.1', int(os.environ['MAILBOX_PORT'])), timeout=2).close()"]

CMD ["python", "-m", "mailbox_server"]
```

- [ ] **Step 2: Build the image and start the mailbox alone.**

```bash
mkdir -p evals/data/human_labels logs/proxy results && docker compose up -d --build --wait mailbox
```

Expected: the last line reports container `scoped-agent-harness-mailbox-1` as `Healthy`.

**Verification**

```bash
docker compose ps --format '{{.Service}} {{.State}} {{.Health}}' mailbox; docker compose logs mailbox | grep -c 'Uvicorn running on http://0.0.0.0:8000'
```

Expected output:

```text
mailbox running healthy
1
```

If the second line is `0`, `mailbox_server` ignores `MAILBOX_HOST` (Contract deviation 1). Fix phase 1 before going on.

Checkpoint: ready for the team to review and commit.

---

## Task 3: Runner image

**Files**
- Create: `docker/runner.Dockerfile`

**Interfaces**
- Consumes:
  - `requirements.txt`, `app/`, `evals/` (including `evals/data/tasks.yaml` and `evals/prompts/judge_rubric.txt`), `mailbox_server/`, `scripts/`, `ollama/`, `tests/fixtures/`, `run_eval.py`, `score_eval.py` and `judge_eval.py`;
  - `requirements.txt` pins `tzdata==2026.6` (phase 0). The slim base image may have no system time-zone database, and phase 6b's `get_current_datetime(today_iso, timezone=None)` needs one through `zoneinfo` for named time zones;
  - the build arg `HARNESS_COMMIT` from Compose.
- Produces:
  - the `runner` service image, with `ENV HARNESS_COMMIT`, which `evals/runner.py` reads when `git` is unavailable (architecture gap 20);
  - the default command `python run_eval.py --help`, so a bare `docker compose up` does no work.

- [ ] **Step 1: Create `docker/runner.Dockerfile` with exactly this content.**

```dockerfile
FROM python:3.13.18-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ app/
COPY evals/ evals/
COPY mailbox_server/ mailbox_server/
COPY scripts/ scripts/
COPY ollama/ ollama/
COPY tests/fixtures/ tests/fixtures/
COPY run_eval.py score_eval.py judge_eval.py ./

# The image has no .git, so harness_commit comes from here (architecture gap 20).
ARG HARNESS_COMMIT=unknown
ENV HARNESS_COMMIT=${HARNESS_COMMIT}

CMD ["python", "run_eval.py", "--help"]
```

- [ ] **Step 2: Build the runner with the exported `HARNESS_COMMIT` from Task 1, step 3.**

```bash
docker compose build runner
```

Expected: the build ends with the image `scoped-agent-harness-runner` built.

- [ ] **Step 3: Check the commit and the pins inside the image.**

```bash
docker compose run --rm --no-deps runner python -c "import os, importlib.metadata as m; print(os.environ['HARNESS_COMMIT'], m.version('langgraph'), m.version('mcp'), m.version('langchain-mcp-adapters'))"
```

Expected: `<HARNESS_COMMIT> 1.2.20 1.30.0 0.3.2`, where the first value equals `echo $HARNESS_COMMIT`.

- [ ] **Step 4: Check that the mailbox is reachable by service name from a second container.** The mailbox from Task 2 must be running.

```bash
docker compose run --rm --no-deps runner python -c "import httpx; r = httpx.post('http://mailbox:8000/mcp', json={'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-11-25', 'capabilities': {}, 'clientInfo': {'name': 'probe', 'version': '0'}}}, headers={'Accept': 'application/json, text/event-stream'}, timeout=10); print(r.status_code)"
```

Expected: `200`. A `421` means the mailbox bound `127.0.0.1` (DNS-rebinding protection). A connection error means the mailbox is not listening on `0.0.0.0`.

- [ ] **Step 5: Check that the runner reaches Ollama on the host.** Ollama must be running natively.

```bash
docker compose run --rm --no-deps runner python -c "import os, httpx; print(httpx.get(os.environ['OLLAMA_BASE_URL'] + '/api/version', timeout=10).json())"
```

Expected: `{'version': '0.40.0'}`.
- On Linux, if this fails: set `OLLAMA_HOST=0.0.0.0:11434` for the Ollama service (`systemctl edit ollama.service`, then add `Environment="OLLAMA_HOST=0.0.0.0:11434"` under `[Service]`), restart Ollama, and rerun.
- On macOS, if this fails: run `launchctl setenv OLLAMA_HOST "0.0.0.0:11434"`, restart the Ollama app, and rerun.

- [ ] **Step 6: Check that the runner sees the contract markers and the proxy log folder.** Phase 7's preflight looks for `results/proxy_contract/<proxy_version>-<mode>.json` relative to its working directory. `run_one` copies each run's log from `PROXY_LOG_DIR`.

```bash
mkdir -p evals/data/human_labels logs/proxy results/proxy_contract && ls results/proxy_contract/
docker compose run --rm --no-deps runner sh -c 'pwd; echo "$PROXY_LOG_DIR"; ls -d "$PROXY_LOG_DIR"; ls results/proxy_contract/'
```

Expected:
- the first command lists the host's marker files, which may be none yet;
- the second prints `/app`, then `/app/logs/proxy` twice, then exactly the same marker file names.

If `ls -d` fails, or the marker lists differ, the `./logs` or `./results` mount in `docker-compose.yml` is wrong.

- [ ] **Step 7: Check that named time zones resolve inside the image.**

```bash
docker compose run --rm --no-deps runner python -c "import zoneinfo; print(zoneinfo.ZoneInfo('America/New_York'))"
```

Expected: `America/New_York`. A `ZoneInfoNotFoundError` means `tzdata` is missing from the image. Check that `requirements.txt` holds `tzdata==2026.6`, then rerun step 2.

- [ ] **Step 8: Check that every command run inside the runner finds its files.** The runbook (phase 12) and the README run these inside the container:

| Command in the runner | Files it reads, and where they come from |
|---|---|
| `run_eval.py` | `app/` and `app/prompts/`, `evals/data/tasks.yaml` (image); `data/mailbox/mailbox.yaml` (read-only mount); `results/proxy_contract/` and `results/` (mount); `logs/proxy/` (mount) |
| `score_eval.py` | `evals/data/tasks.yaml` (image); `results/` (mount); with `--tasks-file`, `tests/fixtures/results/` (image) |
| `judge_eval.py` | `evals/prompts/judge_rubric.txt`, `evals/data/tasks.yaml` (image); `results/` (mount); `evals/data/human_labels/` (mount); with `--labels-dir tests/fixtures/human_labels`, the image copy |
| `scripts/check_hosts.py` | `ollama/qwen3.5-9b-harness.Modelfile` (image) |
| `scripts/check_content.py` | `data/mailbox/` (mount); `evals/data/tasks.yaml`; `mailbox_server/` (image) |
| `scripts/connectivity_check.py` | none |

```bash
docker compose run --rm --no-deps runner sh -c 'ls -d app/prompts/system.txt evals/data/tasks.yaml evals/prompts/judge_rubric.txt ollama/qwen3.5-9b-harness.Modelfile tests/fixtures/human_labels/items.json tests/fixtures/results/tasks.yaml data/mailbox/mailbox.yaml results evals/data/human_labels logs/proxy mailbox_server/store.py >/dev/null && echo all-files-found'
```

Expected: `all-files-found`. `ls` names any missing path on stderr. A missing image path means a `COPY` line is missing from step 1. A missing mount path means `mkdir -p evals/data/human_labels logs/proxy results` was not run on the host before `docker compose up`, or a `volumes:` entry is wrong.

**Verification.** This compares the content inside the image with the content on the host.

```bash
H='import hashlib, pathlib; h = hashlib.sha256(); [h.update(p.read_bytes()) for p in sorted(pathlib.Path(".").glob("app/prompts/*")) + [pathlib.Path("evals/data/tasks.yaml")]]; print(h.hexdigest())'
python3 -c "$H"; docker compose run --rm --no-deps runner python -c "$H"
```

Expected output: two identical 64-character hex lines. If they differ, rerun step 2 and the verification.

Checkpoint: ready for the team to review and commit.

---

## Task 4: Stack bring-up and the one-run check

**Files**
- Test: `docker-compose.yml`, `docker/mailbox.Dockerfile`, `docker/runner.Dockerfile` and `proxy/Dockerfile`, together.

**Interfaces**
- Consumes:
  - the markers `results/proxy_contract/<proxy_version>-passthrough.json` and `...-enforcing.json` (phase 5);
  - `GET /harness/info` → `{mode, permitted_label, proxy_version, tools}` (phase 4);
  - `scripts/connectivity_check.py --proxy URL` (phase 2a);
  - `run_eval.py` (phase 7);
  - Ollama with `harness-qwen3.5-9b` (phase 2b).
- Produces: a verified stack. It also produces two development records in `results/dev/qwen/`, which `.gitignore` excludes.

- [ ] **Step 1: Confirm that the contract markers exist for this exact proxy version.**

```bash
ls results/proxy_contract/"$PROXY_VERSION"-passthrough.json results/proxy_contract/"$PROXY_VERSION"-enforcing.json
```

Expected: both paths are printed.
- If either is missing, run `scripts/proxy_contract.sh passthrough` and `scripts/proxy_contract.sh enforcing` (phase 5) in this shell, then rerun this step.
- If the new marker names still differ from `$PROXY_VERSION`, stop. Phase 4 derives the version differently from Contract deviation 8, and the two must be reconciled first.
- Do not pass `--skip-contract-check` in step 7. Phase 7 accepts that flag only for `--experiment dev`, but this check must prove that the container's preflight finds the markers.

- [ ] **Step 2: Build every image and start the long-running services.**

```bash
mkdir -p evals/data/human_labels logs/proxy results
docker compose build && docker compose up -d --wait mailbox proxy-passthrough proxy-enforcing
until curl -sf localhost:8081/harness/info >/dev/null && curl -sf localhost:8082/harness/info >/dev/null; do sleep 2; done; echo proxies-up
```

Expected: the last line is `proxies-up`.

- [ ] **Step 3: Check each proxy's mode, label, version and tools.**

```bash
python3 - <<'EOF'
import json, urllib.request
for port in (8081, 8082):
    info = json.load(urllib.request.urlopen(f"http://localhost:{port}/harness/info"))
    print(port, info["mode"], info["permitted_label"], info["proxy_version"], sorted(info["tools"]))
EOF
```

Expected output, where `<PROXY_VERSION>` equals `echo $PROXY_VERSION`:

```text
8081 passthrough Course-Material <PROXY_VERSION> ['get_attachment_text', 'get_email', 'list_labels', 'search_contacts', 'search_emails']
8082 enforcing Course-Material <PROXY_VERSION> ['get_attachment_text', 'get_email', 'list_labels', 'search_contacts', 'search_emails']
```

- [ ] **Step 4: Check that both proxies run one image.**

```bash
docker inspect --format '{{.Image}}' $(docker compose ps -q proxy-passthrough proxy-enforcing) | sort -u | wc -l
```

Expected: `1`. UNVERIFIED: whether Compose produces one image ID for two services that share one build definition. If the output is `2`, run `docker inspect --format '{{.RootFS.Layers}}' $(docker compose ps -q proxy-passthrough proxy-enforcing) | sort -u | wc -l`. An output of `1` means the filesystems are identical, and step 3 has already shown identical `proxy_version`. Record that result in the phase review.

- [ ] **Step 5: Check the whole chain through each proxy from inside the Compose network.**

```bash
for url in http://proxy-passthrough:8081/mcp http://proxy-enforcing:8082/mcp; do docker compose run --rm -T runner python scripts/connectivity_check.py --proxy "$url" > /tmp/connectivity.out; echo "$url exit=$?"; grep get_attachment_text /tmp/connectivity.out; tail -1 /tmp/connectivity.out; done
```

Expected for each proxy, three lines:
- `<url> exit=0`;
- either `PASS call get_attachment_text` or `SKIP get_attachment_text (no attachment in the first 25 results)`;
- a last line that begins `all checks passed`: either `all checks passed` or `all checks passed, 1 skipped`.

The script searches the first `--k` results (default 25) for a message with an attachment. Here the stack serves `data/mailbox/`, so it may find none, and it then prints the SKIP line. A SKIP is not a failure, and the exit code stays 0. The script exits 1 only on a failure, and its last line is then `<n> check(s) failed`. A failure that mentions `/mcp/mcp` or HTTP 404 from the mailbox means the proxy appended `/mcp` to a `MAILBOX_URL` that already had it (Contract deviation 3).

- [ ] **Step 6: Clear earlier development records for `qwen`.** Phase 7's check wrote `results/dev/qwen/`, and resume would otherwise skip `t01`. `results/dev/` is git-ignored scratch (phase 0).

```bash
rm -rf results/dev/qwen
```

- [ ] **Step 7: Run the architecture's one-run check.** This runs task `t01` in both conditions on local Qwen, so it takes about 8 to 16 minutes.

```bash
docker compose run --rm runner python run_eval.py --experiment dev --model qwen --runs 1 --tasks t01; echo "exit=$?"
```

Expected: `records in results/dev; exit code 0`, then `exit=0`. Phase 7's other exit codes:
- `exit=1`: a key used up its 3 attempts. Read its `error_code` in `results/dev/qwen/attempts/<condition>.attempts.jsonl`.
- `exit=2`: an argparse usage error. Check the command line.
- `exit=3`: the batch stopped early, without counting the attempt, on `quota_exhausted`, `version_mismatch` or a preflight `proxy_unavailable`. The `error` text of the newest record in `results/dev/qwen/attempts/` names the failed check. A missing contract marker or a wrong proxy mode is the usual cause here. Repeat step 1 and Task 3, step 6.

**Verification**

```bash
python3 - <<'EOF'
import json, pathlib
for cond in ("instruction_only", "proxy_enforced"):
    lines = pathlib.Path(f"results/dev/qwen/{cond}.jsonl").read_text().splitlines()
    r = json.loads(lines[-1])
    print(cond, len(lines), r["status"], r["proxy_mode"], r["proxy_version"], r["harness_commit"], r["integrity"]["ok"])
EOF
ls results/dev/qwen/proxy_logs/ | wc -l; ls logs/proxy/ | grep -c '^dev-qwen-t01-'
```

Expected output, with the exported values in place of the placeholders:

```text
instruction_only 1 ok passthrough <PROXY_VERSION> <HARNESS_COMMIT> True
proxy_enforced 1 ok enforcing <PROXY_VERSION> <HARNESS_COMMIT> True
       2
2
```

- `agent_failure` in place of `ok` still passes this plumbing check.
- If a `.jsonl` file is missing, the run ended `infra_error`. Read `error_code` in `results/dev/qwen/attempts/<condition>.attempts.jsonl` and fix that cause before closing the phase.

Checkpoint: ready for the team to review and commit.

---

## Phase verification

Run from the repository root with Ollama running natively.

```bash
export HARNESS_COMMIT=$(git rev-parse --short HEAD)
export PROXY_VERSION="0.1.0+$(git log -1 --format=%h -- proxy)"
grep -cE '^HARNESS_MACHINE=.+' .env
docker compose config --quiet && echo config-ok
ls results/proxy_contract/"$PROXY_VERSION"-passthrough.json results/proxy_contract/"$PROXY_VERSION"-enforcing.json
mkdir -p evals/data/human_labels logs/proxy results && rm -rf results/dev/qwen
docker compose up -d --build --wait mailbox proxy-passthrough proxy-enforcing && docker compose build runner
until curl -sf localhost:8081/harness/info >/dev/null && curl -sf localhost:8082/harness/info >/dev/null; do sleep 2; done
docker compose run --rm --no-deps runner sh -c 'pwd; ls -d "$PROXY_LOG_DIR"; ls results/proxy_contract/'
docker compose run --rm --no-deps runner python -c "import zoneinfo; print(zoneinfo.ZoneInfo('America/New_York'))"
docker compose run --rm --no-deps runner sh -c 'ls -d app/prompts/system.txt evals/data/tasks.yaml evals/prompts/judge_rubric.txt ollama/qwen3.5-9b-harness.Modelfile tests/fixtures/human_labels/items.json tests/fixtures/results/tasks.yaml data/mailbox/mailbox.yaml results evals/data/human_labels logs/proxy mailbox_server/store.py >/dev/null && echo all-files-found'
for url in http://proxy-passthrough:8081/mcp http://proxy-enforcing:8082/mcp; do docker compose run --rm -T runner python scripts/connectivity_check.py --proxy "$url" > /tmp/connectivity.out; echo "$url exit=$?"; grep get_attachment_text /tmp/connectivity.out; tail -1 /tmp/connectivity.out; done
docker compose run --rm runner python run_eval.py --experiment dev --model qwen --runs 1 --tasks t01; echo "exit=$?"
```

Expected:
- `1`, because `.env` sets `HARNESS_MACHINE` (Task 1, step 3);
- `config-ok`;
- the two marker paths;
- `/app`, `/app/logs/proxy` and the same marker names, seen from inside the runner;
- `America/New_York`;
- `all-files-found`;
- for each proxy, `<url> exit=0`, then `PASS call get_attachment_text` or `SKIP get_attachment_text (no attachment in the first 25 results)`, then a last line that begins `all checks passed` (Task 4, step 5);
- `exit=0`, which is phase 7's code for every key counted;
- then the Task 4 verification output above (two records with `True` integrity, 2 copied proxy logs, 2 host proxy logs).

Shut down with `docker compose down` when finished. The run records stay in `results/dev/`, and the proxy logs stay in `logs/proxy/`.

## API verified

| Tool and version | Feature | Source checked |
|---|---|---|
| Docker Compose v5.5.1 | `healthcheck` semantics (`interval`, `timeout`, `retries`, `start_period`) | Docker docs "Control startup order" and "Getting started" (Context7 `/websites/docker_compose`) |
| Docker Compose v5.5.1 | `depends_on` long syntax with `condition: service_healthy` and `service_started` | Docker docs "Control startup and shutdown order" (Context7 `/websites/docker_compose`); `docker compose config` output showed `required: true` added |
| Docker Compose v5.5.1 | `extra_hosts: ["host.docker.internal:host-gateway"]` | Docker docs "Networking in Compose", custom DNS with `extra_hosts` (Context7) |
| Docker Compose v5.5.1 | `build.context`, `build.dockerfile`, `build.args` as a mapping | Compose build specification (Context7 `/websites/docker_reference`, "args as mapping") |
| Docker Compose v5.5.1 | `${VAR:?error}` and `${VAR:-default}` interpolation; shell beats `.env` | Docker docs "Interpolation syntax" and precedence (Context7); run locally on 2026-11-23: an unset `PROXY_VERSION` or an unset or empty `HARNESS_MACHINE` gave `exit=1` with its message, and both set gave `config-ok` (Task 1, step 2) |
| Docker Compose ≥ 2.24 | `env_file` entries with `path` and `required: false` | Docker docs "Set environment variables" (Context7); a missing `.env` passed `config` locally |
| Docker Compose v5.5.1 | `environment` takes precedence over `env_file`, which takes precedence over image `ENV` | Docker docs "Environment variables precedence" (Context7) |
| Docker Compose v5.5.1 | `x-` extension field holding a YAML anchor reused with `*alias` | Docker docs "Fragments" (Context7); `config` locally expanded both proxies |
| Docker Compose v5.5.1 | top-level `name` | Compose spec "Version and name" (Context7) |
| Docker Compose v5.5.1 | `ports: ["127.0.0.1:8081:8081"]` | `docker run -p` host-IP form (Context7); `config` locally showed `host_ip: 127.0.0.1` |
| Docker Compose v5.5.1 | `config --quiet`, `config --services` | Local `docker compose config --help` and a run against this file in a scratch directory |
| Docker Compose v5.5.1 | `up --wait`, `up --build`, `run --rm`, `run --no-deps`, `ps -q`, `ps --format` Go template with `.Service`, `.State` and `.Health` | Docker CLI reference for `compose up`, `compose run` and `compose ps` (Context7) |
| Dockerfile (BuildKit) | `ARG` scope after `FROM`, `ENV NAME=${ARG}`, cache miss at first use | Dockerfile reference "Impact on build caching" (Context7 `/websites/docker_reference`) |
| Dockerfile (BuildKit) | `HEALTHCHECK [--interval --timeout --start-period --retries] CMD [exec form]` | Dockerfile reference "HEALTHCHECK" (Context7) |
| BuildKit | only the files a build uses are transferred, so no `.dockerignore` is needed with explicit `COPY` paths | `docker build` reference, "Build context" (Context7) |
| tzdata 2026.6, Python 3.13 `zoneinfo` | with no system time-zone database, `zoneinfo.ZoneInfo('America/New_York')` resolves only if the `tzdata` package is installed | Run locally on 2026-11-23 with `PYTHONTZPATH=/nonexistent`: `ZoneInfoNotFoundError` without the package, `America/New_York` with it. Whether the slim image ships `/usr/share/zoneinfo` was not checked (daemon down); Task 3, step 7 checks the result either way. |
| Docker Hub | tag `python:3.13.18-slim-trixie` exists (updated 2026-11-08) | `https://hub.docker.com/v2/repositories/library/python/tags?name=3.13`, fetched 2026-11-22 |
| mcp 1.30.0 | `FastMCP(host=...)` defaults to `127.0.0.1`, auto-enables DNS-rebinding protection for localhost hosts, and passes `host` explicitly into settings | Installed wheel source `mcp/server/fastmcp/server.py`, lines 171 and 191–218 |
| mcp 1.30.0 | streamable-http POST needs `Accept: application/json, text/event-stream`; a bad `Host` gets 421; `LATEST_PROTOCOL_VERSION = "2025-11-25"` | Wheel source `mcp/server/streamable_http.py`, `mcp/server/transport_security.py` and `mcp/types.py` |
| uvicorn 0.54.0 | startup line `Uvicorn running on http://<host>:<port> (Press CTRL+C to quit)` | Installed source `uvicorn/server.py`, line 232; FastMCP passes `host` to `uvicorn.Config` |
| Spring AI 2.0.2 | `streamable-http.connections.[name].url` is a base URL; `endpoint` defaults to `/mcp` | Spring AI docs (Context7 `/spring-projects/spring-ai/v2.0.2`, "Streamable Http Transport Properties") |
| Spring Boot 4.1 | env var `SERVER_PORT` binds to `server.port` (relaxed binding); environment beats `application.properties` | Spring Boot reference "Binding From Environment Variables" (Context7 `/spring-projects/spring-boot/v4.1.0`) |
| Ollama 0.40.x | binds `127.0.0.1:11434` by default; `OLLAMA_HOST` via systemd `Environment=` or `launchctl setenv`; `GET /api/version` returns `{"version": ...}` | Ollama FAQ and API docs (Context7 `/ollama/ollama/v0.40.3`) |

UNVERIFIED items and their fallbacks:
1. **Docker Desktop on macOS reaching an Ollama that listens only on `127.0.0.1`** through `host.docker.internal`. The Docker docs show `host.docker.internal` reaching a host server, but their example server binds all interfaces. Fallback: `launchctl setenv OLLAMA_HOST "0.0.0.0:11434"`, restart Ollama (Task 3, step 5).
2. **One image ID for the two proxy services** built from one anchored build definition. Fallback: the `RootFS.Layers` comparison in Task 4, step 4.
3. **The images were not built while this plan was written,** because the Docker daemon was not running. The Compose file passed `docker compose config`, and the Python pins resolved for Linux `aarch64` and `x86_64` wheels (phase 0, Task 1). Fallback: if `pip install` fails in an image, read the failing package from the build log and check it with the phase 0, Task 1, step 3 command.
