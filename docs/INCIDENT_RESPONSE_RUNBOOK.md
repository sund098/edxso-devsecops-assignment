# Incident Response Runbook (Task 7)

Use this runbook when a **critical operational alert** (e.g., `GenerateTrafficDroppedToZero`, `HighApiErrorRate`, `ApiOrRedisDown`) or **security alert** (`RepeatedAuthFailures`, `AbnormalApiRequestVolume`, `UnexpectedAdminActivity`) fires.

## 1. Triage (First 5 Minutes)
1. Acknowledge the alert in Prometheus (`http://127.0.0.1:9090/alerts`) or your notification channel.
2. Check service health:
   ```bash
   docker compose ps
   curl -fsS http://127.0.0.1:8080/api/health
   ```
3. Classify severity:
   - **SEV-1:** Core generation outage, suspected secret leak, unauthorized data access, or mass billing error.
   - **SEV-2:** Elevated latency/queue backlog, single worker degraded, or isolated scraping burst mitigated by `429`.

## 2. Contain (Stop Ongoing Harm)
- **Bad deployment (e.g., wrong API URL / 5xx spike):** Roll back immediately:
  ```bash
  ./scripts/rollback.sh <previous_image_tag>
  ```
- **Credential / JWT secret leak:** Rotate `JWT_SECRET_KEY`, `REDIS_PASSWORD`, or `APP_DB_PASSWORD` in `.env`/secrets manager and restart affected services (`docker compose up -d api worker`).
- **Active scraping / brute-force:** Tighten Nginx `limit_req` or Cloudflare WAF rule / enable Bot Fight Mode / block offending IP range at edge.
- **Compromised account:** Revoke/rotate user credentials and inspect `audit_logs`.

## 3. Preserve Evidence (Before Destructive Changes)
1. Export container JSON logs with timestamps:
   ```bash
   docker compose logs --since 4h api worker nginx > logs/incident_$(date +%Y%m%d_%H%M).log
   ```
2. Capture a read-only database audit snapshot (`audit_logs`, affected `jobs`, `credit_ledger`).
3. Trace a failed user journey end-to-end using `request_id` or `job_id`:
   ```bash
   grep "<REQUEST_ID_OR_JOB_ID>" logs/incident_*.log
   ```

## 4. Remediate
- **Code / Config defect:** Fix on a branch, verify CI security gates pass (Gitleaks, Trivy, `localhost:8000` check), and redeploy via `./scripts/deploy.sh <new_tag>`.
- **Stuck / abandoned credits:** Preview and execute idempotent reconciliation:
  ```bash
  OWNER_DATABASE_URL=... python3 scripts/reconcile_credits.py --dry-run --stale-minutes 10
  OWNER_DATABASE_URL=... python3 scripts/reconcile_credits.py --stale-minutes 10
  ```

## 5. Recover & Verify
1. Confirm alerts clear in Prometheus (`INACTIVE`).
2. Run automated security verification:
   ```bash
   SEED_USER_PASSWORD=... python3 security/security_checks.py
   ```
3. Run one end-to-end synthetic job (both normal and `simulate_failure: true`) to confirm credits deduct on success and release on failure.

## 6. Communicate
- **Internal:** Post timeline, current status, and next update time (every 30 min during SEV-1).
- **External (if customers impacted):** Notify affected users with exact impact window, remediation status, and credit refund confirmation.
- **Post-Incident:** Schedule a blameless postmortem within 48 hours using `docs/INCIDENT_POSTMORTEM.md` as the template.
