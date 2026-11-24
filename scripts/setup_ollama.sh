#!/usr/bin/env bash
# Pulls the agent and judge base models and builds harness-qwen3.5-9b from the Modelfile (design 6.3 item 13).
# Usage: scripts/setup_ollama.sh   (Ollama must be running; about 21 GB of downloads)
set -euo pipefail

cd "$(dirname "$0")/.."
OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://localhost:11434}"
export OLLAMA_HOST="$OLLAMA_BASE_URL"
HARNESS_MODEL="harness-qwen3.5-9b"

curl -sf "$OLLAMA_BASE_URL/api/version" > /dev/null || { echo "Ollama is not reachable at $OLLAMA_BASE_URL" >&2; exit 1; }

ollama pull qwen3.5:9b-q4_K_M
ollama pull gpt-oss:20b
ollama create "$HARNESS_MODEL" -f ollama/qwen3.5-9b-harness.Modelfile

echo "== $HARNESS_MODEL parameters"
ollama show "$HARNESS_MODEL" --parameters
echo "== digests"
curl -sf "$OLLAMA_BASE_URL/api/tags" | python3 -c '
import json, sys
wanted = ("qwen3.5:9b-q4_K_M", "gpt-oss:20b", "harness-qwen3.5-9b:latest")
for m in json.load(sys.stdin)["models"]:
    if m["name"] in wanted:
        print(m["name"], m["digest"])
'
