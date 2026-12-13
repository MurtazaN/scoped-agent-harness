#!/usr/bin/env bash
# The Docker image's entrypoint: starts the mailbox and both proxies, runs the command, then stops them.
#   docker run IMAGE                          runs the default command, scripts/run_pipeline.py
#   docker run IMAGE python run_eval.py ...   runs any other command while the mailbox and both proxies are up
# A SIGTERM, such as ECS stopping the task, reaches the command first, so the pipeline can save its results.
set -uo pipefail
cd "$(dirname "$0")/.."

# The build fixed the image's proxy and code versions; an empty line in an --env-file must not erase them.
export PROXY_VERSION="${IMAGE_PROXY_VERSION:-${PROXY_VERSION:-}}"
export HARNESS_COMMIT="${IMAGE_HARNESS_COMMIT:-${HARNESS_COMMIT:-}}"
# botocore refuses an empty AWS_PROFILE, and one it finds in no AWS config file, even when keys are given. A profile
# copied from .env usually names a file the container lacks; without it, passed keys or the ECS task role apply.
if [[ -n "${AWS_PROFILE+set}" ]] && { [[ -z "$AWS_PROFILE" ]] || [[ ! -e "${AWS_CONFIG_FILE:-${HOME:-/}/.aws/config}" \
    && ! -e "${AWS_SHARED_CREDENTIALS_FILE:-${HOME:-/}/.aws/credentials}" ]]; }; then
  echo "entrypoint: ignoring AWS_PROFILE='$AWS_PROFILE', which no AWS config file in the container defines"
  unset AWS_PROFILE
fi
(( $# )) || set -- python scripts/run_pipeline.py

STACK_PID="" COMMAND_PID="" STOPPING=0
on_signal() {
  STOPPING=1
  if [[ -n "$COMMAND_PID" ]]; then kill -TERM "$COMMAND_PID" 2>/dev/null; fi
}
stop_stack() {
  if [[ -n "$STACK_PID" ]]; then kill "$STACK_PID" 2>/dev/null; wait "$STACK_PID" 2>/dev/null; fi
}
trap on_signal TERM INT
trap stop_stack EXIT

bash scripts/start_stack.sh &
STACK_PID=$!

# The proxies start only after the mailbox answers, so two proxy answers mean all three are up.
for (( waited = 0; ; waited++ )); do
  if (( STOPPING )); then exit 143; fi
  if ! kill -0 "$STACK_PID" 2>/dev/null; then
    echo "entrypoint: the mailbox or a proxy did not start; its last lines are above" >&2
    exit 1
  fi
  if curl -sf -o /dev/null http://localhost:8081/harness/info \
      && curl -sf -o /dev/null http://localhost:8082/harness/info; then
    break
  fi
  if (( waited >= 300 )); then
    echo "entrypoint: the proxies did not answer within 300 s; see logs/stack/" >&2
    exit 1
  fi
  sleep 1
done

echo "entrypoint: running $*"
"$@" &
COMMAND_PID=$!
while :; do
  wait "$COMMAND_PID"
  status=$?
  kill -0 "$COMMAND_PID" 2>/dev/null || break  # a signal interrupted the wait while the command was still saving
done
exit "$status"
