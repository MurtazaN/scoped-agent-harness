#!/usr/bin/env bash
# Runs the proxy contract suite in one mode against the fixture mailbox, then stops both servers.
#   scripts/proxy_contract.sh passthrough|enforcing
set -euo pipefail

MODE="${1:-}"
if [[ "$MODE" != "passthrough" && "$MODE" != "enforcing" ]]; then
  echo "usage: scripts/proxy_contract.sh passthrough|enforcing" >&2
  exit 2
fi

cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-.venv/bin/python}"
MAILBOX_PORT="${CONTRACT_MAILBOX_PORT:-8100}"
PROXY_PORT="${CONTRACT_PROXY_PORT:-8181}"
FIXTURE_DIR="tests/fixtures/mailbox"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/proxy-contract-$MODE.XXXXXX")"
MAILBOX_PID=""
PROXY_PID=""

# Same formula as the Docker build (phase 10), so the tested and the recorded proxy_version agree.
if [[ -z "${PROXY_VERSION:-}" ]]; then
  sha="$(git log -1 --format=%h -- proxy 2>/dev/null || true)"
  if [[ -z "$sha" ]]; then
    echo "proxy/ has no commit in this checkout: commit it, or set PROXY_VERSION" >&2
    exit 1
  fi
  PROXY_VERSION="0.1.0+$sha"
fi

cleanup() {
  [[ -n "$PROXY_PID" ]] && kill "$PROXY_PID" 2>/dev/null || true
  [[ -n "$MAILBOX_PID" ]] && kill "$MAILBOX_PID" 2>/dev/null || true
  wait 2>/dev/null || true
  echo "server output and proxy logs: $WORK_DIR"
}
trap cleanup EXIT

# Waits until our own process has logged its start line and the URL answers; another server on the port never counts.
wait_for() {
  local url="$1" pid="$2" log="$3" started="$4"
  for _ in $(seq 1 90); do
    if ! kill -0 "$pid" 2>/dev/null; then echo "process $pid exited before $url answered; see $log" >&2; return 1; fi
    if grep -q "$started" "$log" && curl -s -o /dev/null "$url"; then return 0; fi
    sleep 1
  done
  echo "timed out waiting for $url" >&2
  return 1
}

for port in "$MAILBOX_PORT" "$PROXY_PORT"; do
  if curl -s -o /dev/null "http://localhost:$port/"; then
    echo "port $port is already in use; stop that server or set CONTRACT_MAILBOX_PORT / CONTRACT_PROXY_PORT" >&2
    exit 1
  fi
done

(cd proxy && ./mvnw -q -B -DskipTests package)

# The file-backed fixture server lives with the proxy tests, apart from the real mailbox server.
PYTHONPATH=tests/proxy_contract MAILBOX_PORT="$MAILBOX_PORT" MAILBOX_DATA_DIR="$FIXTURE_DIR" \
  "$PYTHON" -m fixture_mailbox > "$WORK_DIR/mailbox.out" 2>&1 &
MAILBOX_PID=$!
wait_for "http://localhost:$MAILBOX_PORT/healthz" "$MAILBOX_PID" "$WORK_DIR/mailbox.out" "Uvicorn running on"

SERVER_PORT="$PROXY_PORT" MODE="$MODE" MAILBOX_URL="http://localhost:$MAILBOX_PORT" \
  LOG_DIR="$WORK_DIR/proxy" PROXY_VERSION="$PROXY_VERSION" \
  java -jar proxy/target/scoped-proxy.jar > "$WORK_DIR/proxy.out" 2>&1 &
PROXY_PID=$!
wait_for "http://localhost:$PROXY_PORT/harness/info" "$PROXY_PID" "$WORK_DIR/proxy.out" "Started ProxyApplication"

PROXY_URL="http://localhost:$PROXY_PORT/mcp" PROXY_LOG_DIR="$WORK_DIR/proxy" EXPECTED_MODE="$MODE" \
  MAILBOX_URL="http://localhost:$MAILBOX_PORT" FIXTURE_DIR="$FIXTURE_DIR" \
  "$PYTHON" -m pytest tests/proxy_contract -q
