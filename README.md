# EDXSO — DevSecOps & Product Security Intern Assignment 1

A reproducible, security-hardened demo implementation of the **EDXSO AI Content Studio** built strictly with free/open-source tools and synthetic fictional data.

> **Rules & Safety Compliance:**
> - Free tiers & open-source tools only (no paid services, no payment methods).
> - Zero committed secrets (`.env.example` contains placeholders only; `.env` is gitignored).
> - All test users and datasets are synthetic and clearly marked **fictional** (`*.fictional@edxso-test.local`).
> - No third-party or EDXSO production systems were tested; all scripts target your local demo stack only.
> - Performance metrics are **real local measurements** — `docs/LOAD_TEST_REPORT.md` records the exact Locust `2.46.0` runs (2 workers vs. 4 workers).

## Quick Start (Local Docker Compose)

```bash
cp .env.example .env
# Edit .env and replace all CHANGE_ME placeholders (e.g., openssl rand -hex 32)

docker compose up -d --build
```

Access locally:
- **Web App:** `[http://127.0.0.1:8080](http://127.0.0.1:8080)`
- **Grafana Dashboard:** `[http://127.0.0.1:3001](http://127.0.0.1:3001)` *(remapped from `3000` due to Windows excluded port range; login with `GF_SECURITY_ADMIN_USER` / `GF_SECURITY_ADMIN_PASSWORD` from `.env`)*
- **Prometheus Alerts:** `[http://127.0.0.1:9090/alerts](http://127.0.0.1:9090/alerts)`

## Assignment Deliverables Map

| Deliverable | Location |
|---|---|
| **1. GitHub Repository Code** | `frontend/`, `api/`, `worker/`, `db/`, `nginx/`, `docker-compose.yml`, `.github/workflows/ci.yml`, `scripts/`, `load_tests/`, `security/` |
| **2. Architecture & Security Visuals** | `docs/diagrams/system_architecture.png`, `docs/diagrams/security_trust_boundaries.png`, `docs/diagrams/security_risk_heatmap.png`, `docs/diagrams/diagrams.mmd` |
| **3. Monitoring & Alerting Evidence** | Provisioned Grafana dashboard (`monitoring/grafana/dashboards/edxso_overview.json`) + 8 Prometheus alerts (`monitoring/prometheus/alert_rules.yml`), plus live screenshots in `docs/evidence/` |
| **4. Security Evidence** | `docs/ATTACK_SURFACE_MAP.md`, `docs/FINDINGS_REGISTER.md`, `security/security_checks.py`, `security/scraping_test.py`, `security/cloudflare_waf_rules.md` |
| **5. Test Reports** | `docs/LOAD_TEST_REPORT.md`, `load_tests/k6_generate.js`, `load_tests/locustfile.py` |
| **6. Incident Postmortem** | `docs/INCIDENT_POSTMORTEM.md` (blameless analysis of the fictional Friday 10:05–14:10 IST incident + refund SQL plan) |
| **7. Runbooks** | `docs/RUNBOOK_SETUP_DEPLOY_ROLLBACK.md`, `docs/INCIDENT_RESPONSE_RUNBOOK.md` |
| **Core Question Answer** | `docs/CORE_QUESTION_ANSWER.md` |

## AI Tool Disclosure *(Required by Assignment Rules)*

- **AI Tool Used:** Gemini (Google)
- **Tasks Assisted:** Scaffolding the Docker Compose stack, FastAPI/Celery credit-reservation logic, PostgreSQL RLS schema, Prometheus/Grafana configs, CI/CD workflow, security/load-test scripts, documentation drafts (postmortem, runbooks, attack-surface map), and architecture diagrams.
- **Independently Verified by Candidate:** - **Environment & Infrastructure Troubleshooting:** Enabled Windows Virtual Machine Platform and WSL2, installed Docker Desktop `4.103.0`, resolved a Windows reserved-port bind conflict on `127.0.0.1:3000` by remapping Grafana to `127.0.0.1:3001`, and brought up all 10+ containerized services cleanly with healthchecks passing. - **Synthetic Data & Least-Privilege Verification:** Seeded clearly marked fictional test accounts (`alice.fictional@edxso-test.local`, `bob.fictional@edxso-test.local`, `admin.fictional@edxso-test.local`) via `db/seed.py` using local `.env` secrets only (`.env` excluded from Git).- **Edge Protection & Rate-Limiting Proof:** Executed `security/scraping_test.py` against the local demo stack confirming `HTTP 429` burst mitigation, and verified Nginx's `api_auth` limiter (`5r/m burst=5`) throttled brute-force logins starting at attempt 7 (`401` → `429`).- **Live Observability & Alert Firing:** Generated real API traffic, verified the provisioned Grafana dashboard (`[http://127.0.0.1:3001](http://127.0.0.1:3001)`), intentionally pushed invalid login attempts past the `> 10` threshold in 5 minutes to trigger `RepeatedAuthFailures` in Prometheus (`[http://127.0.0.1:9090/alerts](http://127.0.0.1:9090/alerts)`), and saved visual evidence.- **Measured Load Testing & Analysis:** Executed two 50-user headless Locust `2.46.0` runs (60s each, 2 workers vs. 4 workers), documenting real throughput (`5.38 → 5.61 req/s`), p95 latency (`84 → 83 ms`), edge auth throttling (`44/50` logins returning `429` from shared IP `127.0.0.1`), and `POST /api/generate` failure improvement (`9 × HTTP 500` → `0 failures`) in `docs/LOAD_TEST_REPORT.md`.