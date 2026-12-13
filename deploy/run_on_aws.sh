#!/usr/bin/env bash
# Runs the experiment on AWS from start to finish, asking yes or no before each step:
#   1. terraform apply           the VPC, endpoints, ECR repository, bucket, roles, cluster and task definition
#   2. scripts/push_image.sh     build the image and push it to ECR
#   3. aws ecs run-task          start one pipeline run on Fargate
#   4. wait for it               print its logs until the task stops, then its exit code
#   5. aws s3 sync               download the results-MM-DD-HH-MM folder it uploaded into results-aws/
# Answering no stops the script; run it again to continue, as every step can be repeated.
#   deploy/run_on_aws.sh
# Needs terraform, the AWS CLI and docker, and deploy/terraform/terraform.tfvars (from terraform.tfvars.example).
set -euo pipefail
cd "$(dirname "$0")/.."

TF_DIR=deploy/terraform
POLL_S=30

say() { echo; echo "==> $*"; }
fail() { echo "run_on_aws: $*" >&2; exit 1; }
tf_out() { terraform -chdir="$TF_DIR" output -raw "$1"; }

# Asks until the answer is yes or no; a no ends the script.
confirm() {
  local answer
  while true; do
    read -r -p "$1 [yes/no] " answer || fail "no answer (end of input); stopping"
    case "$(printf '%s' "$answer" | tr '[:upper:]' '[:lower:]')" in
      y | yes) return 0 ;;
      n | no)
        echo "Stopped here. Run deploy/run_on_aws.sh again to continue; every step can be repeated."
        exit 0
        ;;
      *) echo "Please answer yes or no." ;;
    esac
  done
}

for tool in terraform aws docker; do
  command -v "$tool" >/dev/null 2>&1 || fail "$tool is not installed or not on PATH"
done
if [[ ! -f "$TF_DIR/terraform.tfvars" ]]; then
  cp "$TF_DIR/terraform.tfvars.example" "$TF_DIR/terraform.tfvars"
  fail "created $TF_DIR/terraform.tfvars from the example; set bedrock_model and the rest in it, then run this again"
fi

say "AWS account in use"
aws sts get-caller-identity --query '[Account, Arn]' --output text || fail "the AWS CLI has no working credentials"
echo "Settings in $TF_DIR/terraform.tfvars:"
grep -Ev '^[[:space:]]*(#|$)' "$TF_DIR/terraform.tfvars" | sed 's/^/  /' || true

# ----- 1. infrastructure -----
say "Step 1 of 5: terraform apply (Terraform shows its plan and asks for its own 'yes' before changing anything)"
terraform -chdir="$TF_DIR" init -input=false >/dev/null || fail "terraform init failed"
terraform -chdir="$TF_DIR" apply || fail "terraform apply did not complete, so nothing else was done"

REGION="$(tf_out region)"
CLUSTER="$(tf_out cluster)"
LOG_GROUP="$(tf_out log_group)"
RESULTS="$(tf_out results_s3_uri)"
IMAGE="$(tf_out image)"
RUN_TASK="$(tf_out run_task_command)"

# ----- 2. image -----
say "Step 2 of 5: build the image and push it to $IMAGE"
confirm "Build and push the image now? (say no only if the current code is already pushed)"
scripts/push_image.sh "${IMAGE##*:}"

# ----- 3. start -----
say "Step 3 of 5: start one pipeline run on Fargate in $REGION (it is billed while it runs)"
confirm "Start the ECS task now?"
TASK_ARN="" FAILURE=""
read -r TASK_ARN FAILURE < <(eval "$RUN_TASK --query '[tasks[0].taskArn, failures[0].reason]' --output text") || true
if [[ -z "$TASK_ARN" || "$TASK_ARN" == "None" ]]; then
  fail "ECS did not start the task: ${FAILURE:-no reason given}"
fi
TASK_ID="${TASK_ARN##*/}"
echo "Started task $TASK_ID"
echo "To stop it yourself: aws ecs stop-task --region $REGION --cluster $CLUSTER --task $TASK_ID"

# ----- 4. wait -----
say "Step 4 of 5: wait for the task and print its logs"
confirm "Follow the task until it stops? (no leaves it running; check it in the ECS console)"
TAIL_PID=""
stop_tail() {
  if [[ -n "$TAIL_PID" ]]; then
    kill "$TAIL_PID" 2>/dev/null || true
    wait "$TAIL_PID" 2>/dev/null || true # reaped quietly, without the shell's "Terminated" line
  fi
  TAIL_PID=""
}
trap 'stop_tail; echo; echo "Stopped watching; the task keeps running. Stop it with:"; \
  echo "  aws ecs stop-task --region $REGION --cluster $CLUSTER --task $TASK_ID"; exit 130' INT
LAST=""
while true; do
  STATUS="" EXIT_CODE="" REASON=""
  read -r STATUS EXIT_CODE REASON < <(aws ecs describe-tasks --region "$REGION" --cluster "$CLUSTER" \
    --tasks "$TASK_ARN" --query 'tasks[0].[lastStatus, containers[0].exitCode, stoppedReason]' --output text) || true
  if [[ -z "$STATUS" ]]; then # a failed call, such as a network blip: try again at the next poll
    sleep "$POLL_S"
    continue
  fi
  if [[ "$STATUS" != "$LAST" ]]; then
    echo "[$(date +%H:%M:%S)] task is $STATUS"
    LAST="$STATUS"
  fi
  # The container's log stream exists once it runs: <stream prefix>/<container>/<task id>.
  if [[ -z "$TAIL_PID" && "$STATUS" == "RUNNING" ]]; then
    aws logs tail "$LOG_GROUP" --region "$REGION" --log-stream-names "harness/harness/$TASK_ID" \
      --follow --since 1h --format short &
    TAIL_PID=$!
  fi
  [[ "$STATUS" == "STOPPED" ]] && break
  sleep "$POLL_S"
done
sleep 10 # the last lines reach CloudWatch a little after the container exits
stop_tail
trap - INT

echo
case "$EXIT_CODE" in
  0) echo "The pipeline finished: every run done, judged and scored (exit 0)." ;;
  1) echo "The pipeline exited 1: some runs or steps did not finish; what it has was uploaded." ;;
  2) echo "The pipeline exited 2: a setting is wrong (see the logs above); nothing ran." ;;
  143) echo "The pipeline was stopped (exit 143) after uploading what it had." ;;
  None | "") echo "The container did not run: ${REASON:-no reason given}" ;;
  *) echo "The pipeline exited $EXIT_CODE: ${REASON:-see the logs above}" ;;
esac

# ----- 5. results -----
say "Step 5 of 5: download the results from $RESULTS/"
LATEST="$(aws s3 ls "$RESULTS/" --region "$REGION" 2>/dev/null | awk '$1 == "PRE" && $2 ~ /^results-/ {print $2}' | sort | tail -1)"
LATEST="${LATEST%/}"
if [[ -z "$LATEST" ]]; then
  echo "No results-MM-DD-HH-MM folder in $RESULTS/ (nothing ran, or the upload failed; see the logs)."
  exit 0
fi
echo "The newest upload is $LATEST."
confirm "Download it into results-aws/$LATEST/?"
aws s3 sync "$RESULTS/$LATEST/" "results-aws/$LATEST/" --region "$REGION" --only-show-errors
echo "Downloaded to results-aws/$LATEST/, laid out as <experiment>/<model>/."
echo "Score or label it as in README section 4, for example:"
echo "  python score_eval.py results-aws/$LATEST/<experiment>/<model>"
