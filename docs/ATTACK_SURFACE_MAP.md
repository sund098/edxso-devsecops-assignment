# Application Attack Surface Map (Task 6)

> Scope: This map covers **only** the local/owned EDXSO AI Content Studio demo system built in this repository. No third-party or production EDXSO systems were scanned or tested.

## 1. Entry Points, Routes & Domains

| Surface | Path / Endpoint | Auth Required | Role | Exposure | Data / Action |
|---|---|---|---|---|---|
| **Public Web App** | `GET /` (via Nginx `:8080`) | No | Anonymous | Edge (`edge_net`) | Static HTML/CSS/JS bundle |
| **Healthcheck** | `GET /healthz`, `GET /api/health` | No | Anonymous | Edge / Internal | Liveness status only (no secrets/versions) |
| **Authentication** | `POST /api/auth/login` | No | Anonymous | Edge (rate-limited `5r/m`) | Verifies bcrypt password, issues short-lived JWT |
| **User Profile & Credits** | `GET /api/me` | JWT Bearer | `user`, `admin` | Edge → API | Returns own balance, reserved & available credits |
| **Job Creation** | `POST /api/generate` | JWT Bearer | `user`, `admin` | Edge (rate-limited `2r/s`) | Reserves credits atomically, enqueues Celery job |
| **Job Listing** | `GET /api/jobs` | JWT Bearer | `user`, `admin` | Edge → API | Lists caller's own jobs (admins see all via RLS) |
| **Job Status (IDOR target)** | `GET /api/jobs/{id}` | JWT Bearer | Owner or `admin` | Edge → API | Returns single job; returns `404` for other users' IDs |
| **Job Retry** | `POST /api/jobs/{id}/retry` | JWT Bearer | Owner or `admin` | Edge → API | Re-queues failed job without double-charging |
| **Admin Audit Trail** | `GET /api/admin/audit-logs` | JWT Bearer | `admin` only | Edge → API | Reads security audit log (`403` for normal users) |
| **Metrics Endpoint** | `GET /metrics` | Blocked at Edge | Internal Prometheus | `app_net` only | Nginx returns `403` externally |
| **Database** | `postgres:5432` | DB credentials | `edxso_app` (least-priv) | `data_net` only | Users, jobs, credit ledger, audit logs (RLS enabled) |
| **Queue Broker** | `redis:6379` | `REDIS_PASSWORD` | API / Worker | `data_net` only | Celery `video_jobs` queue |

## 2. User Roles & Trust Boundaries
- **Anonymous Visitor:** Can load static UI and call `/api/auth/login` (strictly rate-limited). Cannot read jobs, ledger, metrics, or internal DB/Redis.
- **Authenticated Standard User (`role=user`):** Can view own profile/credits, submit jobs within own credit limit, poll/retry own jobs. Cannot access another user's jobs (IDOR blocked by RLS + owner filter) or admin endpoints (`403`).
- **Administrator (`role=admin`):** Can inspect `/api/admin/audit-logs` and view jobs across users; every admin action is recorded in `audit_logs` and counted by `edxso_admin_actions_total`.
- **Background Worker (`worker_mode`):** Runs on internal `data_net` / `app_net` only, no public port, updates job status and commits/releases credits idempotently.

## 3. Public Configuration vs. True Secrets

| Item | Classification | Safe in Frontend Bundle? | Where Stored |
|---|---|---|---|
| Relative API path (`/api`) | Public Config | **Yes** | `frontend/public/app.js` |
| App display name / credit cost label | Public Config | **Yes** | `frontend/public/index.html` |
| `JWT_SECRET_KEY` | **True Secret** | **No** | `.env` / Secrets Manager |
| `DATABASE_URL` / `APP_DB_PASSWORD` | **True Secret** | **No** | `.env` / Secrets Manager |
| `OWNER_DATABASE_URL` / `POSTGRES_PASSWORD` | **True Secret** | **No** | `.env` / Secrets Manager (seed/migration only) |
| `REDIS_PASSWORD` | **True Secret** | **No** | `.env` / Secrets Manager |
| Proprietary AI prompts / rendering logic | **Proprietary IP** | **No** | Server-side Worker only |

## 4. Object Storage & Third-Party Integrations
- In this free-tier demo, rendered videos are represented by synthetic placeholder URLs (`https://fictional-cdn.edxso-test.local/renders/{job_id}.mp4`).
- In production with Supabase Storage / S3: buckets **must** be private with **signed, short-lived URLs** issued only after checking job ownership (matching `user_id`), never public read buckets.
