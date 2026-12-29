#!/usr/bin/env bash
set -euo pipefail

# Safely triggers the RepeatedAuthFailures security alert against your LOCAL stack
# so you can capture a genuine screenshot of an alert firing in Prometheus/Grafana.

TARGET="${1:-http://127.0.0.1:8080}"
echo "==> Sending 15 invalid login attempts to ${TARGET}/api/auth/login (local demo only)..."
for i in $(seq 1 15); do
  curl -s -o /dev/null -w "Attempt $i: HTTP %{http_code}\n" \
    -X POST "${TARGET}/api/auth/login" \
    -H "Content-Type: application/json" \
    -d '{"email":"nobody.fictional@edxso-test.local","password":"wrong-password"}'
done
echo "==> Done! Open http://127.0.0.1:9090/alerts in ~60-90 seconds to see RepeatedAuthFailures PENDING/FIRING."
