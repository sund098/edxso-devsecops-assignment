#!/usr/bin/env bash
set -euo pipefail

# Reproducible build & deploy script for EDXSO AI Content Studio
TAG="${1:-$(git rev-parse --short HEAD 2>/dev/null || echo local)}"

if [ ! -f .env ]; then
  echo "ERROR: .env file not found. Copy .env.example to .env and fill placeholders."
  exit 1
fi

echo "==> Running preflight check: ensuring frontend has no hardcoded localhost:8000"
if grep -rn "localhost:8000" frontend/public/; then
  echo "BLOCKED: Hardcoded localhost:8000 detected in frontend/public/!"
  exit 1
fi

echo "==> Saving current IMAGE_TAG for rollback (if set)"
if [ -f .last_deployed_tag ]; then
  cp .last_deployed_tag .previous_deployed_tag
fi

echo "==> Deploying IMAGE_TAG=${TAG}"
export IMAGE_TAG="${TAG}"
docker compose build --pull
docker compose up -d --remove-orphans

echo "${TAG}" > .last_deployed_tag
echo "==> Waiting for API healthcheck..."
sleep 8
curl -fsS http://127.0.0.1:8080/api/health
echo ""
echo "==> Deployment complete! Frontend: http://127.0.0.1:8080 | Grafana: http://127.0.0.1:3000 | Prometheus: http://127.0.0.1:9090"
