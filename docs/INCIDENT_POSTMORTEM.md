# Blameless Incident Postmortem — Video Generation Outage & Erroneous Credit Deduction

> **Notice:** This postmortem analyzes the **fictional incident** provided in the EDXSO Assignment 1 brief. All customer counts, systems, and owners are marked fictional for assessment purposes.

| Field | Value |
|---|---|
| **Incident ID** | INC-2026-FRI-001 *(fictional)* |
| **Severity** | SEV-1 (Complete outage of core paid feature + billing integrity impact) |
| **Date** | Friday *(exact date omitted in brief)* |
| **Duration** | **4 hours 5 minutes** (10:05 IST → 14:10 IST) |
| **Time to Detect (TTD)** | **2 hours 35 minutes** (10:05 IST → 12:40 IST, customer report via WhatsApp) |
| **Time to Identify (TTI)** | **3 hours 25 minutes** (10:05 IST → 13:30 IST) |
| **Time to Mitigate (TTM)** | **4 hours 5 minutes** (10:05 IST → 14:10 IST, manual rollback) |
| **Status** | Mitigated; credit reconciliation pending execution |

---

## 1. Executive Summary
On a Friday morning at **10:05 IST**, a new version of the AI Content Studio frontend was deployed manually. Because the production frontend bundle pointed to `http://localhost:8000/api` instead of a relative/environment-configured API URL (`/api`), every customer click on **Generate Video** failed immediately after **10:20 IST**. Sign-ups continued normally, masking the outage from basic uptime checks. Crucially, the legacy billing path deducted credits *before* generation succeeded, leaving **312 failed generations** with unrefunded credits. The outage went undetected for **2 hours 35 minutes** until a customer reported it via WhatsApp at **12:40 IST**. A manual rollback at **14:10 IST** restored service.

## 2. Customer & Business Impact
- **312 failed video generation attempts** between 10:20 IST and 14:10 IST (~3.8 hours of feature downtime).
- **Direct billing integrity impact:** Paid credits were deducted for all 312 failed jobs without automatic release or refund.
- **Reputational impact:** Customers discovered the outage before engineering did, eroding trust in the platform's billing reliability.
- **Operational impact:** Manual diagnosis and rollback consumed engineering time on a Friday afternoon, followed by a manual credit reconciliation effort.

## 3. Timeline (IST)

| Time (IST) | Event | Category |
|---|---|---|
| **10:05** | New frontend version deployed manually on Friday morning. | Trigger |
| **10:20** | Sign-ups continue normally, but every **Generate Video** click fails. Credits are still deducted. | Impact Start |
| **12:40** | First customer complaint arrives via WhatsApp (**2h 35m undetected**). | Detection (External) |
| **13:30** | Developer discovers production frontend is calling `http://localhost:8000/api`. | Root Cause Identified |
| **14:10** | Old frontend version restored manually. 312 generations failed; credits still unrefunded. | Mitigation |

## 4. Root Cause Analysis (Blameless)
In a blameless review, we ask *what system gaps allowed a human mistake to reach customers and persist for 4 hours*:

1. **Direct Root Cause — Hardcoded Local API Endpoint:** The frontend build embedded `http://localhost:8000/api` rather than a relative path (`/api`) or build-time validated environment variable. Browsers in production attempted to call the user's own machine instead of the EDXSO API gateway.
2. **Contributing Factor — Manual Friday Deployment Without Guardrails:** Deploying manually without CI/CD automated checks meant no grep/lint rule blocked `localhost:8000`, and no post-deploy synthetic smoke test clicked "Generate Video" before traffic ramped.
3. **Contributing Factor — Unsafe Credit Deduction Timing:** Credits were deducted synchronously on click/request initiation instead of using an **atomic reserve → commit-on-success / release-on-failure** state machine backed by an idempotent ledger.
4. **Detection Gap — Absence of Business-Metric Alerting:** Sign-ups and HTTP 200 frontend page loads continued, so basic host/uptime monitors stayed green. No alert watched for *zero `/api/generate` backend requests while logins continued*.

## 5. Practical Plan to Identify Affected Users & Reconcile Credits

### Step 1: Freeze & Snapshot Evidence
Export read-only snapshots of `jobs`, `credit_ledger`, and Nginx/frontend access logs covering `10:00–14:20 IST` so audit records are preserved before any balance updates.

### Step 2: Identify Affected Jobs & Users (SQL Query)
Using the new schema (`db/init.sql`) or equivalent legacy tables:

```sql
-- Identify all failed/uncommitted jobs during the incident window
SELECT
    j.user_id,
    u.email,
    COUNT(j.id)           AS failed_jobs,
    SUM(j.credit_cost)    AS total_credits_to_refund,
    MIN(j.created_at)     AS first_failure,
    MAX(j.created_at)     AS last_failure
FROM jobs j
JOIN users u ON u.id = j.user_id
WHERE j.created_at >= '2026-XX-XX 10:00:00+05:30'
  AND j.created_at <= '2026-XX-XX 14:20:00+05:30'
  AND j.status IN ('failed', 'queued', 'processing')
  AND j.credit_status IN ('charged', 'reserved')
GROUP BY j.user_id, u.email
ORDER BY total_credits_to_refund DESC;
```
*(Note: Because the frontend called `localhost:8000`, any legacy records created before calling the generation backend — such as frontend-triggered credit deductions logged in `credit_ledger` without a matching succeeded `job` — must also be joined on `event_type = 'commit'` where `job.status != 'succeeded'`.)*

### Step 3: Execute Idempotent Refund Reconciliation
1. Run `python3 scripts/reconcile_credits.py --dry-run --stale-minutes 10` to verify the exact count (expected: **312 jobs**) and total credits.
2. Execute without `--dry-run` inside a single DB transaction using unique `idempotency_key = 'reconcile-refund:<job_id>'` so running the script twice **can never double-refund**.
3. Cross-check that `SUM(refund_ledger_entries) == SUM(erroneous_deductions)`.

### Step 4: Proactive Customer Communication
Email each affected user (transparently, without blaming individuals) confirming:
- The outage window and cause at a high level,
- Exact number of failed jobs and credits restored,
- Updated available credit balance, and
- Confirmation that future retries/failures will never charge credits.

## 6. Corrective Actions (Owners & Priorities)

| # | Action Item | Owner (Fictional Role) | Priority | Target | Verification |
|---|---|---|---|---|---|
| 1 | Replace hardcoded API URLs with relative `/api` in `frontend/public/app.js` and add CI gate blocking `localhost:8000` in `.github/workflows/ci.yml` & `scripts/deploy.sh`. | Frontend Lead | **P0** | Immediate | **Implemented in repo** |
| 2 | Migrate credit billing to atomic **reserve → commit-on-success / release-on-failure** with immutable `credit_ledger` and `idempotency_key`. | Backend Lead | **P0** | Immediate | **Implemented in repo** |
| 3 | Deploy Prometheus alert `GenerateTrafficDroppedToZero` (fires in **3 minutes** when logins > 0 and `/api/generate` == 0) plus `HighApiErrorRate` and `HighJobFailureRate`. | DevOps / SRE | **P0** | Immediate | **Implemented in repo** |
| 4 | Reconcile and refund all 312 failed generations via `scripts/reconcile_credits.py` after dry-run sign-off. | Billing Ops + Backend | **P0** | Day 1 | Dry-run + ledger audit |
| 5 | Prohibit manual production deployments; require tagged CI/CD releases with automated smoke test (login → generate → poll → cleanup) and no Friday deploys without approval. | Platform Lead | **P1** | Week 1 | Branch protection + CI |
| 6 | Add browser-side Real User Monitoring (RUM) / CSP `connect-src 'self'` so calling `http://localhost:8000` is both blocked and logged immediately. | Security Eng | **P1** | Week 1 | **CSP implemented in Nginx** |
| 7 | Implement one-command rollback (`scripts/rollback.sh`) tested monthly in staging. | DevOps / SRE | **P2** | Week 2 | **Script implemented in repo** |

## 7. Controls That Would Have Prevented or Shortened the Incident
- **Prevention (CI/CD + CSP):**
  - The static CI check `grep -rn "localhost:8000" frontend/public/` would have **blocked the release before deployment**.
  - Nginx `Content-Security-Policy: connect-src 'self'` prevents the browser from sending requests to unintended origins like `localhost:8000`.
- **Prevention of Billing Impact:**
  - The `reserve → commit-on-success` ledger ensures **zero users are ever charged** when a job fails or never starts.
- **Faster Detection (< 5 minutes instead of 2h 35m):**
  - `GenerateTrafficDroppedToZero` detects the exact symptom (logins continuing while `/api/generate` drops to zero) within **3 minutes**.
  - A synthetic canary running every 5 minutes against `/api/generate` would catch client-side failures even during low traffic.
