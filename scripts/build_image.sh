#!/usr/bin/env bash
# Builds the harness image (the Dockerfile at the repository root) with its version strings taken from git.
#   scripts/build_image.sh [tag]                        default tag scoped-agent-harness:latest
#   PLATFORM=linux/arm64 scripts/build_image.sh [tag]   for an ECS task whose runtimePlatform is ARM64
# The platform defaults to linux/amd64, ECS Fargate's default, so an image built on an ARM machine still runs there.
set -euo pipefail
cd "$(dirname "$0")/.."

TAG="${1:-scoped-agent-harness:latest}"
PLATFORM="${PLATFORM:-linux/amd64}"
# The formula scripts/proxy_contract.sh uses, so the image reports the proxy build the contract suite tested.
if [[ -z "${PROXY_VERSION:-}" ]]; then
  sha="$(git log -1 --format=%h -- proxy 2>/dev/null || true)"
  if [[ -z "$sha" ]]; then
    echo "proxy/ has no commit in this checkout: commit it, or set PROXY_VERSION" >&2
    exit 1
  fi
  PROXY_VERSION="0.2.0+$sha"
fi
# The commit the code came from, marked -dirty when uncommitted changes are built into the image.
if [[ -z "${HARNESS_COMMIT:-}" ]]; then
  HARNESS_COMMIT="$(git describe --always --dirty --abbrev=7 --exclude '*' 2>/dev/null || echo unknown)"
fi

echo "building $TAG for $PLATFORM: proxy $PROXY_VERSION, harness $HARNESS_COMMIT"
docker build --platform "$PLATFORM" \
  --build-arg PROXY_VERSION="$PROXY_VERSION" \
  --build-arg HARNESS_COMMIT="$HARNESS_COMMIT" \
  -t "$TAG" .
