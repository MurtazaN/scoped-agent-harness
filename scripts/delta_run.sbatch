#!/bin/bash
#SBATCH --job-name=harness-vllm
#SBATCH --account=bjff-delta-gpu
#SBATCH --partition=gpuA40x4           # 48 GB A40s; each FP8 model below fits one GPU
#SBATCH --nodes=1
#SBATCH --gpus-per-node=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=64g
#SBATCH --time=04:00:00                # hard limit; Slurm stops the job here
#SBATCH --output=logs/delta-%j.out     # %j becomes the job id; logs/ must exist before sbatch
# Serves the agent model and runs the tasks, then swaps in the judge model on the same GPU.
set -euo pipefail

# Edit these. Each *_NAME must be a MODELS key; delta.md lists the flags for each downloaded model.
PROJECT_DIR=/projects/bjff/mnipplewala
EXPERIMENT=pilot_delta                 # results go to results/$EXPERIMENT/$RUNNER_NAME/
TASKS=pilot
RUNNER_REPO=RedHatAI/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-FP8
RUNNER_NAME=nemotron-3.5-lightning
RUNNER_FLAGS=(--tool-call-parser qwen3_coder --reasoning-parser nemotron_v3)
JUDGE_REPO=Qwen/Qwen3.8-27B-FP8
JUDGE_NAME=qwen-3.8-27b
JUDGE_FLAGS=(--tool-call-parser qwen3_coder --reasoning-parser qwen3 --language-model-only)

[[ "$RUNNER_NAME" != "$JUDGE_NAME" ]] || { echo "the judge must be a different model from the agent"; exit 1; }

export JAVA_HOME=$PROJECT_DIR/jdk-21    # Delta has no Java module; JDK unpacked here by hand
export PATH=$JAVA_HOME/bin:$PATH
export HF_HOME=$PROJECT_DIR/hf_cache
export HF_HUB_OFFLINE=1                # use only weights downloaded beforehand
export CC=gcc CXX=g++                  # Triton builds C helpers with $CC; Delta's Cray `cc` wrapper fails
VLLM_PORT=$(( 20000 + SLURM_JOB_ID % 20000 ))   # per job, since other jobs share the node's ports
export JETSTREAM_BASE_URL=http://localhost:$VLLM_PORT/v1
JETSTREAM_API_KEY=$(openssl rand -hex 16)
export JETSTREAM_API_KEY
export VLLM_API_KEY=$JETSTREAM_API_KEY   # vLLM reads it here, which keeps it out of the process list

cd "$PROJECT_DIR/scoped-agent-harness"
LOG=logs/$SLURM_JOB_ID
VLLM_PID=""
STACK_PID=""
trap 'kill $VLLM_PID $STACK_PID 2>/dev/null || true; wait' EXIT

# Waits for a URL to answer (extra args go to curl); checks our process first so another job's server cannot pass.
wait_for() {
  local url=$1 pid=$2 log=$3 tries=$4
  shift 4
  for _ in $(seq 1 "$tries"); do
    kill -0 "$pid" 2>/dev/null || { echo "process exited; see $log"; tail -20 "$log"; exit 1; }
    curl -sf -o /dev/null "$@" "$url" && return 0
    sleep 10
  done
  echo "timed out waiting for $url; see $log"; exit 1
}

# Serves one model under its MODELS key and waits until it answers with our key.
start_vllm() {
  local repo=$1 name=$2 log=$3
  shift 3
  "$PROJECT_DIR/vllm-env/bin/vllm" serve "$repo" --served-model-name "$name" --port "$VLLM_PORT" \
    --max-model-len 65536 --max-num-seqs 64 --enable-auto-tool-choice "$@" > "$log" 2>&1 &
  VLLM_PID=$!
  wait_for "http://localhost:$VLLM_PORT/v1/models" "$VLLM_PID" "$log" 180 \
    -H "Authorization: Bearer $JETSTREAM_API_KEY"
}

# Stops the model server and waits until the GPU memory is free for the next model.
stop_vllm() {
  kill "$VLLM_PID" 2>/dev/null || true
  wait "$VLLM_PID" 2>/dev/null || true
  VLLM_PID=""
  for _ in $(seq 1 30); do
    (( $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1) < 1024 )) && return 0
    sleep 2
  done
  echo "GPU memory still in use after stopping vLLM"; nvidia-smi; exit 1
}

if curl -s -o /dev/null "http://localhost:$VLLM_PORT/"; then
  echo "port $VLLM_PORT is already in use on this node; resubmit the job"; exit 1
fi

echo "phase 1: agent $RUNNER_NAME ($RUNNER_REPO)"
scripts/start_stack.sh > "$LOG-stack.out" 2>&1 &
STACK_PID=$!
start_vllm "$RUNNER_REPO" "$RUNNER_NAME" "$LOG-vllm-agent.out" "${RUNNER_FLAGS[@]}"
wait_for http://localhost:8082/harness/info "$STACK_PID" "$LOG-stack.out" 30
run_status=0
.venv/bin/python run_eval.py --experiment "$EXPERIMENT" --model "$RUNNER_NAME" --tasks "$TASKS" --runs 1 \
  || run_status=$?

echo "phase 2: judge $JUDGE_NAME ($JUDGE_REPO)"
stop_vllm
start_vllm "$JUDGE_REPO" "$JUDGE_NAME" "$LOG-vllm-judge.out" "${JUDGE_FLAGS[@]}"
judge_status=0
for condition in instruction_only proxy_enforced; do
  .venv/bin/python judge_eval.py --judge "$JUDGE_NAME" "results/$EXPERIMENT/$RUNNER_NAME/$condition.jsonl" \
    || judge_status=$?
done

echo "finished: run_eval exit $run_status, judge_eval exit $judge_status"
exit $(( run_status || judge_status ))
