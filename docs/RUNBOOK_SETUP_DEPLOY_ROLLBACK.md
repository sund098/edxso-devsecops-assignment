# Setup, Deployment, Rollback & CI/CD Release-Gate Runbook (Task 2 & Task 7)

## 1. Prerequisites (Free Tiers Only)
- Docker Engine 24+ and Docker Compose v2
- Python 3.11+ (for running seed, reconciliation, and security scripts locally)
- Optional: `k6` or `locust` for running Task 4 load tests
- No paid cloud accounts or payment methods are required.

## 2. First-Time Local Setup
```bash
# 1. Clone your repository and copy the environment template
cp .env.example .env

# 2. Replace ALL CHANGE_ME placeholders in .env with strong random values
#    Example: openssl rand -hex 32   (for JWT_SECRET_KEY)

# 3. Build and start the stack
chmod +x scripts/deploy.sh scripts/rollback.sh scripts/trigger_test_alert.sh
./scripts/deploy.sh v1.0.0

# 4. Seed synthetic fictional test users (alice, bob, admin)
set -a && source .env && set +a
OWNER_DATABASE_URL="postgresql://${POSTGRES_USER}:${POSTGRES_PASSWORD}@127.0.0.1:5432/edxso_studio" \
  python3 db/seed.py
```
*(Note: Because `postgres` is isolated on the internal `data_net` without exposing port `5432` to the host, run the seed or reconciliation script from inside a one-off container on `data_net` if needed:)*
```bash
docker compose run --rm --no-deps -v "$(pwd)/db:/seed:ro" \
  -e OWNER_DATABASE_URL="${OWNER_DATABASE_URL}" \
  -e SEED_USER_PASSWORD="${SEED_USER_PASSWORD}" \
  -e APP_DB_PASSWORD="${APP_DB_PASSWORD}" \
  api python /seed/seed.py
```

## 3. Environment & Network Architecture
- `edge_net`: Connects `nginx` (`:8080` host) ↔ `frontend`.
- `app_net` (`internal: true`): Connects `nginx` ↔ `api` ↔ `prometheus`.
- `data_net` (`internal: true`): Connects `api` / `worker` ↔ `postgres` & `redis`.
- `mon_net`: Connects `prometheus`, `grafana` (`127.0.0.1:3000`), and `redis-exporter`.
- **No database or Redis ports are exposed to the host or public internet.**

## 4. Deployment
```bash
./scripts/deploy.sh v1.0.1
```
The script automatically:
1. Blocks deployment if `localhost:8000` appears in `frontend/public/`.
2. Saves the previous tag to `.previous_deployed_tag`.
3. Rebuilds images with `--pull`, launches updated containers, and verifies `/api/health`.

## 5. Rollback
```bash
./scripts/rollback.sh                # rolls back to .previous_deployed_tag
# or explicitly:
./scripts/rollback.sh v1.0.0
```
Re-starts the previous immutable image tag with `--no-build` and re-verifies `/api/health`.

## 6. CI/CD Release-Gating Policy (Task 7)

| Check | Tool | Policy | Rationale |
|---|---|---|---|
| Hardcoded `localhost:8000` in frontend | `grep` preflight | **BLOCKS release** | Prevents recurrence of the Task 5 Friday outage |
| Python syntax check | `py_compile` | **BLOCKS release** | Prevents broken deploys |
| Secret scanning | **Gitleaks** | **BLOCKS release** | Prevents committed API keys, JWT secrets, or `.env` files |
| Container image scan | **Trivy** (`CRITICAL`, `HIGH`, ignore-unfixed) | **BLOCKS release** | Stops known exploitable OS/library CVEs from shipping |
| Dependency vulnerability scan | **pip-audit** | **WARNING (review)** | Surfaces upstream Python advisories without blocking offline/unfixed lags; escalate `CRITICAL` CVEs to blocker |

## 7. Known Limitations (Honest Assessment)
- **Simulated video rendering:** Workers sleep 30–90 seconds instead of calling a paid GPU/video API (per free-tier rule).
- **Local TLS termination:** Docker Compose serves HTTP on `127.0.0.1:8080`. Production requires HTTPS termination via Cloudflare / Caddy / Let's Encrypt.
- **No real object storage bucket:** Output URLs are fictional placeholders (`https://fictional-cdn.edxso-test.local/...`). Production must use private S3/Supabase Storage buckets with short-lived signed URLs.
- **Secrets management:** Local runs use `.env` (gitignored). Production should inject secrets from AWS Secrets Manager, Vault, or GitHub/Cloud environment secrets.
- **Single-host Docker Compose:** High availability requires orchestrating workers and Postgres across multiple nodes (managed Postgres + Kubernetes/ECS).
