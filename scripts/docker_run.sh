#!/usr/bin/env bash
# Rebuilds the harness image if the code changed, then runs a command in it with .env, results/ and the answer keys.
#   scripts/docker_run.sh [pipeline flags]          runs scripts/run_pipeline.py; with no flags, the full_run experiment
#   scripts/docker_run.sh python judge_eval.py ...  runs any other command while the mailbox and both proxies are up
set -euo pipefail
cd "$(dirname "$0")/.."

IMAGE="${IMAGE:-scoped-agent-harness:latest}"
# docker run -v would create a missing .env as an empty folder, and every model call would then fail.
if [[ ! -f .env ]]; then
  echo "no .env in $PWD: run cp .env.example .env and fill in the keys" >&2
  exit 1
fi
mkdir -p results evals/data/human_labels

echo "docker_run: building $IMAGE (cached when nothing changed)..."
log="$(mktemp)"
if ! scripts/build_image.sh "$IMAGE" >"$log" 2>&1; then
  cat "$log" >&2
  rm -f "$log"
  exit 1
fi
rm -f "$log"

if [[ $# -eq 0 || "$1" == -* ]]; then
  set -- python scripts/run_pipeline.py "$@"
fi
extra=()
if [[ "$(uname -s)" == Linux ]]; then  # Docker Desktop provides both of these on macOS and Windows
  extra+=(--user "$(id -u):$(id -g)" --add-host host.docker.internal:host-gateway)
fi
# ${extra[@]+...} keeps an empty array legal under set -u in the bash 3.2 that macOS ships.
exec docker run --rm ${extra[@]+"${extra[@]}"} \
  -v "$PWD/.env:/app/.env:ro" \
  -v "$PWD/results:/app/results" \
  -v "$PWD/evals/data/human_labels:/app/evals/data/human_labels" \
  -e OLLAMA_BASE_URL=http://host.docker.internal:11434 \
  "$IMAGE" "$@"
