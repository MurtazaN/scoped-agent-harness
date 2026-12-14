#!/usr/bin/env bash
# Starts the mailbox (8000), the pass-through proxy (8081) and the enforcing proxy (8082); Ctrl-C stops all three.
#   scripts/start_stack.sh        (MAILBOX_DATA_DIR=tests/fixtures/mailbox serves the 8 test messages instead)
# PROXY_JAR=<path> runs that prebuilt proxy jar instead of building one; the Docker image's entrypoint does this.
set -euo pipefail

cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-.venv/bin/python}"
JAR="${PROXY_JAR:-proxy/target/scoped-proxy.jar}"
OUT=logs/stack
mkdir -p "$OUT"
MAILBOX_PID=""; PASS_PID=""; ENF_PID=""

cleanup() {
  for pid in "$ENF_PID" "$PASS_PID" "$MAILBOX_PID"; do
    [[ -n "$pid" ]] && kill "$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
  echo "stopped the mailbox and both proxies"
}
# A signal exits at once, so a stop during start-up never goes on to start the next server; EXIT then cleans up.
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Waits until the process answers on its URL; stops if the process exits first.
wait_for() {
  local url="$1" pid="$2" log="$3"
  for _ in $(seq 1 90); do
    if ! kill -0 "$pid" 2>/dev/null; then
      echo "failed to start; last lines of $log:" >&2
      tail -5 "$log" >&2
      exit 1
    fi
    curl -sf -o /dev/null "$url" && return 0
    sleep 1
  done
  echo "timed out waiting for $url; see $log" >&2
  exit 1
}

for port in 8000 8081 8082; do
  if curl -s -o /dev/null "http://localhost:$port/"; then
    echo "port $port is already in use; stop that server first" >&2
    exit 1
  fi
done

if [[ -z "${PROXY_JAR:-}" ]]; then
  echo "building the proxy..."
  (cd proxy && ./mvnw -q -B -DskipTests package)
fi
export PROXY_VERSION="${PROXY_VERSION:-0.2.0+$(git log -1 --format=%h -- proxy)}"

"$PYTHON" -m mailbox_server > "$OUT/mailbox.out" 2>&1 &
MAILBOX_PID=$!
wait_for http://localhost:8000/healthz "$MAILBOX_PID" "$OUT/mailbox.out"

MODE=passthrough MAILBOX_URL=http://localhost:8000 java -jar "$JAR" > "$OUT/proxy-passthrough.out" 2>&1 &
PASS_PID=$!
MODE=enforcing SERVER_PORT=8082 MAILBOX_URL=http://localhost:8000 java -jar "$JAR" > "$OUT/proxy-enforcing.out" 2>&1 &
ENF_PID=$!
wait_for http://localhost:8081/harness/info "$PASS_PID" "$OUT/proxy-passthrough.out"
wait_for http://localhost:8082/harness/info "$ENF_PID" "$OUT/proxy-enforcing.out"

echo "ready: $(head -1 "$OUT/mailbox.out")"
echo "ready: instruction_only proxy http://localhost:8081/mcp, proxy_enforced proxy http://localhost:8082/mcp"
echo "proxy version $PROXY_VERSION; server output in $OUT/; press Ctrl-C to stop"
wait
