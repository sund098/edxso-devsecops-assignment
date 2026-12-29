#!/usr/bin/env bash
set -euo pipefail

# Safe rollback to previous locally tagged Docker image
TARGET_TAG="${1:-$(cat .previous_deployed_tag 2>/dev/null || true)}"

if [ -z "${TARGET_TAG}" ]; then
  echo "ERROR: No target tag provided and .previous_deployed_tag not found."
  echo "Usage: ./scripts/rollback.sh <previous_image_tag>"
  exit 1
fi

echo "==> Rolling back stack to IMAGE_TAG=${TARGET_TAG}"
export IMAGE_TAG="${TARGET_TAG}"
docker compose up -d --no-build --remove-orphans

echo "==> Verifying API health after rollback..."
sleep 5
curl -fsS http://127.0.0.1:8080/api/health
echo ""
echo "==> Rollback to ${TARGET_TAG} succeeded."
