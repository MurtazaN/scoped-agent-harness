#!/usr/bin/env bash
# Builds the harness image and pushes it to the ECR repository deploy/terraform created.
#   scripts/push_image.sh                 pushes :latest, the tag the task definition uses by default
#   scripts/push_image.sh v1              pushes :v1; set image_tag = "v1" in terraform.tfvars and apply to run it
#   ECR_REPO=<account>.dkr.ecr.<region>.amazonaws.com/<name> scripts/push_image.sh   without Terraform state
# Needs docker and the AWS CLI, logged in to the account the repository is in; and terraform unless ECR_REPO is set.
# PLATFORM, PROXY_VERSION and HARNESS_COMMIT pass through to scripts/build_image.sh.
set -euo pipefail
cd "$(dirname "$0")/.."

TAG="${1:-latest}"
TF_DIR=deploy/terraform

if [[ ! "$TAG" =~ ^[A-Za-z0-9_][A-Za-z0-9._-]{0,127}$ ]]; then
  echo "push_image: '$TAG' is not a valid image tag (letters, digits, '.', '_', '-'; up to 128)" >&2
  exit 2
fi

need() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "push_image: $1 is not installed or not on PATH" >&2
    exit 1
  fi
}
need docker
need aws

# The repository: ECR_REPO, else Terraform's output.
if [[ -n "${ECR_REPO:-}" ]]; then
  REPO="$ECR_REPO"
else
  need terraform
  if ! REPO="$(terraform -chdir="$TF_DIR" output -raw ecr_repository_url 2>/dev/null)" || [[ -z "$REPO" ]]; then
    echo "push_image: no ecr_repository_url in $TF_DIR's state; run terraform apply there first, or set ECR_REPO" >&2
    exit 1
  fi
fi

# <account>.dkr.ecr.<region>.amazonaws.com/<name>
REGISTRY="${REPO%%/*}"
if [[ ! "$REGISTRY" =~ ^[0-9]{12}\.dkr\.ecr\.([a-z0-9-]+)\.amazonaws\.com$ ]]; then
  echo "push_image: '$REPO' does not look like an ECR repository URL" >&2
  exit 1
fi
REGION="${BASH_REMATCH[1]}"
IMAGE="$REPO:$TAG"

echo "push_image: logging in to $REGISTRY"
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY"

scripts/build_image.sh "$IMAGE"

echo "push_image: pushing $IMAGE"
docker push "$IMAGE"
echo "push_image: pushed $IMAGE"

# The task definition runs one tag; say so when this push is not it.
if [[ -z "${ECR_REPO:-}" ]]; then
  RUNS="$(terraform -chdir="$TF_DIR" output -raw image 2>/dev/null || true)"
  if [[ -n "$RUNS" && "$RUNS" != "$IMAGE" ]]; then
    echo "push_image: note: the task definition runs $RUNS, not this image;" \
      "set image_tag = \"$TAG\" in $TF_DIR/terraform.tfvars and run terraform apply" >&2
  fi
fi
