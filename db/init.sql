-- ============================================================
-- EDXSO AI Content Studio — Database Schema & Row Level Security
-- Runs automatically on first PostgreSQL startup.
-- ============================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. Least-privilege application role (cannot DROP tables or bypass RLS)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'edxso_app') THEN
        CREATE ROLE edxso_app LOGIN PASSWORD 'CHANGE_ME_STRONG_APP_PASSWORD' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END
$$;

-- 2. Users table (synthetic/fictional test accounts only)
CREATE TABLE IF NOT EXISTS users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           TEXT UNIQUE NOT NULL,
    password_hash   TEXT NOT NULL,
    role            TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    credit_balance  INTEGER NOT NULL DEFAULT 0 CHECK (credit_balance >= 0),
    reserved_credits INTEGER NOT NULL DEFAULT 0 CHECK (reserved_credits >= 0),
    is_fictional    BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT check_reserved_le_balance CHECK (reserved_credits <= credit_balance)
);

-- 3. Jobs table (async video ad generation jobs)
CREATE TABLE IF NOT EXISTS jobs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    idempotency_key     TEXT NOT NULL,
    request_id          TEXT,
    prompt_summary      TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'queued'
                        CHECK (status IN ('queued', 'processing', 'succeeded', 'failed', 'refunded')),
    credit_cost         INTEGER NOT NULL DEFAULT 10 CHECK (credit_cost > 0),
    credit_status       TEXT NOT NULL DEFAULT 'reserved'
                        CHECK (credit_status IN ('reserved', 'charged', 'released')),
    retry_count         INTEGER NOT NULL DEFAULT 0,
    max_retries         INTEGER NOT NULL DEFAULT 2,
    simulate_failure    BOOLEAN NOT NULL DEFAULT FALSE,
    output_url          TEXT,
    error_message       TEXT,
    celery_task_id      TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at        TIMESTAMPTZ,
    UNIQUE (user_id, idempotency_key)
);

CREATE INDEX IF NOT EXISTS idx_jobs_user_id ON jobs(user_id);
CREATE INDEX IF NOT EXISTS idx_jobs_status_updated ON jobs(status, updated_at);

-- 4. Immutable Credit Ledger (prevents double-charging & enables reconciliation)
CREATE TABLE IF NOT EXISTS credit_ledger (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    job_id          UUID REFERENCES jobs(id) ON DELETE RESTRICT,
    event_type      TEXT NOT NULL CHECK (event_type IN ('grant', 'reserve', 'commit', 'release', 'refund')),
    amount          INTEGER NOT NULL,
    idempotency_key TEXT UNIQUE NOT NULL,
    note            TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ledger_user_id ON credit_ledger(user_id);
CREATE INDEX IF NOT EXISTS idx_ledger_job_id ON credit_ledger(job_id);

-- 5. Security Audit Log
CREATE TABLE IF NOT EXISTS audit_logs (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  TEXT,
    user_id     UUID,
    action      TEXT NOT NULL,
    resource    TEXT,
    outcome     TEXT NOT NULL,
    ip_address  TEXT,
    metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================
-- Row Level Security (RLS)
-- Application sets `SET LOCAL app.current_user_id = '<uuid>';`
-- and `SET LOCAL app.current_user_role = 'user'|'admin';`
-- ============================================================
ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE credit_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE users ENABLE ROW LEVEL SECURITY;

-- Users can only view their own profile; admins can view all
DROP POLICY IF EXISTS users_select_policy ON users;
CREATE POLICY users_select_policy ON users
    FOR SELECT
    USING (
        current_setting('app.current_user_role', true) = 'admin'
        OR id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        OR current_setting('app.auth_lookup', true) = 'true'
    );

DROP POLICY IF EXISTS users_update_policy ON users;
CREATE POLICY users_update_policy ON users
    FOR UPDATE
    USING (
        current_setting('app.current_user_role', true) = 'admin'
        OR id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        OR current_setting('app.worker_mode', true) = 'true'
    );

-- Jobs: strict owner isolation (admins & worker can manage)
DROP POLICY IF EXISTS jobs_isolation_select ON jobs;
CREATE POLICY jobs_isolation_select ON jobs
    FOR SELECT
    USING (
        current_setting('app.current_user_role', true) = 'admin'
        OR current_setting('app.worker_mode', true) = 'true'
        OR user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
    );

DROP POLICY IF EXISTS jobs_isolation_insert ON jobs;
CREATE POLICY jobs_isolation_insert ON jobs
    FOR INSERT
    WITH CHECK (
        user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
    );

DROP POLICY IF EXISTS jobs_isolation_update ON jobs;
CREATE POLICY jobs_isolation_update ON jobs
    FOR UPDATE
    USING (
        current_setting('app.current_user_role', true) = 'admin'
        OR current_setting('app.worker_mode', true) = 'true'
    );

-- Credit Ledger: users see only their own entries; worker/admin can append
DROP POLICY IF EXISTS ledger_select_policy ON credit_ledger;
CREATE POLICY ledger_select_policy ON credit_ledger
    FOR SELECT
    USING (
        current_setting('app.current_user_role', true) = 'admin'
        OR current_setting('app.worker_mode', true) = 'true'
        OR user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
    );

DROP POLICY IF EXISTS ledger_insert_policy ON credit_ledger;
CREATE POLICY ledger_insert_policy ON credit_ledger
    FOR INSERT
    WITH CHECK (
        current_setting('app.current_user_role', true) = 'admin'
        OR current_setting('app.worker_mode', true) = 'true'
        OR user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
    );

-- 6. Least-privilege table grants
GRANT CONNECT ON DATABASE edxso_studio TO edxso_app;
GRANT USAGE ON SCHEMA public TO edxso_app;
GRANT SELECT, UPDATE ON users TO edxso_app;
GRANT SELECT, INSERT, UPDATE ON jobs TO edxso_app;
GRANT SELECT, INSERT ON credit_ledger TO edxso_app;
GRANT INSERT, SELECT ON audit_logs TO edxso_app;
-- Note: No DELETE privilege granted on ledger, jobs, or audit_logs (immutable trail)
