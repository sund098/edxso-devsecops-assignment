# Security Findings Register & Remediation Evidence (Task 6)

> All testing is scoped exclusively to the local/owned EDXSO AI Content Studio demo application. Run `python3 security/security_checks.py` and `python3 security/scraping_test.py` against your running Docker Compose stack to capture live retest logs.

## Findings Register

| ID | Severity | Affected Asset | Issue / Vulnerability | Business Impact | Recommended Fix | Owner | Status & Retest |
|---|---|---|---|---|---|---|---|
| **F-01** | **CRITICAL** | Frontend (`app.js`) | Hardcoded `http://localhost:8000/api` in legacy frontend (Task 5 incident scenario). | Complete feature outage in production; customers unable to generate videos. | Use relative `/api`, add CSP `connect-src 'self'`, and CI grep gate in `.github/workflows/ci.yml`. | Frontend Lead | **Remediated** — CI check & `security_checks.py` confirm absence. |
| **F-02** | **CRITICAL** | Billing / Worker | Synchronous credit deduction prior to generation completion. | Users charged for failed or timed-out jobs (312 jobs in fictional incident). | Atomic `reserve → commit-on-success / release-on-failure` + immutable `credit_ledger` + idempotency key. | Backend Lead | **Remediated** — verified via `simulate_failure: true` test flow. |
| **F-03** | **HIGH** | `GET /api/jobs/{id}` & DB | Potential Insecure Direct Object Reference (IDOR) if API queries by `job_id` alone without owner check / RLS. | User B could read User A's private ad prompts, job metadata, and output URLs. | Enforce PostgreSQL Row Level Security (`db/init.sql`) using `SET LOCAL app.current_user_id` + least-privilege `edxso_app` role; return `404` on mismatch. | Backend / DB | **Remediated** — `security_checks.py` tests Bob → Alice job (`HTTP 404`). |
| **F-04** | **HIGH** | `GET /metrics` | Prometheus metrics endpoint exposed if API port is published directly. | Reveals internal routes, request volume, latency, and error spikes to attackers. | Remove public port on `api`; restrict `/metrics` at Nginx (`deny all; return 403;`) on `edge_net`. | DevOps | **Remediated** — `security_checks.py` verifies `GET /metrics` returns `403`. |
| **F-05** | **MEDIUM** | `/api/auth/login`, `/api/generate` | No edge rate limiting or bot/scanner user-agent filtering. | Credential stuffing, queue flooding, and rapid automated credit exhaustion. | Configure Nginx rate-limit zones (`5r/m` auth, `2r/s` generate) + scanner UA block + Cloudflare free-tier WAF blueprint. | Security Eng | **Remediated (Edge)** — verify with `security/scraping_test.py` (`403` on scanner UA, `429` on burst). |
| **F-06** | **MEDIUM** | Frontend & HTTP Headers | Missing CSP, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`. | Clickjacking, MIME-sniffing, and unintended cross-origin connections. | Add strict security headers in `nginx/nginx.conf` (`connect-src 'self'`, `frame-ancestors 'none'`). | DevOps | **Remediated** — `security_checks.py` checks response headers. |
| **F-07** | **MEDIUM** | `GET /api/admin/audit-logs` | Risk of missing RBAC guard exposing audit logs to normal users. | Reconnaissance of user emails, IPs, and operational metadata. | Enforce `Depends(require_admin)` returning `403` + audit-log admin reads + Prometheus alert `UnexpectedAdminActivity`. | Backend Lead | **Remediated** — `security_checks.py` confirms Alice receives `403`. |
| **F-08** | **LOW** | Containers (`api`, `worker`, `frontend`) | Default container images run as `root` with writable root filesystem. | Larger blast radius if an app-level RCE occurs. | Run as non-root UID (`10001`/`10002`), `read_only: true` + `tmpfs: /tmp`, `no-new-privileges:true`. | DevOps | **Remediated** — defined in Dockerfiles & `docker-compose.yml`. |

## Before / After Remediation Evidence (Summary of 2+ Key Fixes)

### Fix 1: Hardcoded API Endpoint & Missing CSP (`F-01`, `F-06`)
- **Before (Legacy Incident State):**
  - Frontend called `fetch("http://localhost:8000/api/generate")`.
  - Browser response lacked `Content-Security-Policy`, so calls to `localhost` failed silently on the customer's machine.
- **After (Remediated State):**
  - Frontend uses `const API_BASE = "/api";` (`frontend/public/app.js`).
  - Nginx injects `Content-Security-Policy: default-src 'self'; connect-src 'self'; ...`
  - CI pipeline (`.github/workflows/ci.yml`) fails immediately if `localhost:8000` appears anywhere in `frontend/public/`.
  - **Retest:** Run `python3 security/security_checks.py` → `[PASS] Frontend Bundle Hygiene` & `[PASS] Security Headers`.

### Fix 2: Cross-User Job Access / IDOR & DB Isolation (`F-03`)
- **Before (Vulnerable Pattern):**
  - Query `SELECT * FROM jobs WHERE id = %s` with a privileged DB user returns any user's job if the attacker guesses/obtains the UUID.
- **After (Remediated State):**
  - `db/init.sql` creates least-privilege role `edxso_app` (`NOBYPASSRLS`) and enables `ROW LEVEL SECURITY` on `jobs`, `users`, and `credit_ledger`.
  - API sets `SET LOCAL app.current_user_id = '<jwt_sub>'` inside every DB transaction.
  - **Retest:** Run `SEED_USER_PASSWORD=... python3 security/security_checks.py` → Bob requesting Alice's `job_id` receives `HTTP 404` (no existence oracle).

### Fix 3: Edge Rate Limiting & Metrics Exposure (`F-04`, `F-05`)
- **Before:** Direct `api:8000` exposed `/metrics` (`HTTP 200`) and accepted unlimited bursts.
- **After:** Nginx blocks `/metrics` (`HTTP 403`), blocks known scanner UAs (`HTTP 403`), and enforces rate limits (`HTTP 429` on bursts).
- **Retest:** Run `python3 security/scraping_test.py` against `http://127.0.0.1:8080`.
