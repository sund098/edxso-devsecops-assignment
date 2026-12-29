"""EDXSO AI Content Studio — FastAPI Backend.
Implements async job dispatch, atomic credit reservation, owner RBAC,
PostgreSQL Row Level Security context, structured JSON logging, and metrics.
"""
import logging
import os
import time
import uuid
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

import psycopg2
from celery import Celery
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from psycopg2.extras import Json, RealDictCursor
from pydantic import BaseModel, Field

from app.auth import create_access_token, get_current_user, require_admin, verify_password
from app.logging_config import job_id_ctx, request_id_ctx, setup_logging
from app.metrics import (
    ADMIN_ACTIONS_TOTAL,
    AUTH_FAILURES_TOTAL,
    CREDIT_RESERVATIONS_TOTAL,
    GENERATE_REQUESTS_TOTAL,
    HTTP_REQUEST_DURATION,
    HTTP_REQUESTS_TOTAL,
    JOBS_BY_STATUS,
)

setup_logging(os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger("edxso.api")

APP_DB_URL = os.environ["APP_DB_URL"]
REDIS_URL = os.environ["REDIS_URL"]
CREDIT_COST = int(os.environ.get("VIDEO_GENERATION_CREDIT_COST", "10"))
MAX_RETRIES = int(os.environ.get("JOB_MAX_RETRIES", "2"))
ALLOWED_ORIGINS = [
    o.strip()
    for o in os.environ.get("ALLOWED_ORIGINS", "http://localhost:8080").split(",")
    if o.strip()
]

celery_client = Celery("edxso_tasks", broker=REDIS_URL, backend=REDIS_URL)

app = FastAPI(title="EDXSO AI Content Studio API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID", "Idempotency-Key"],
)


@contextmanager
def db_connection(
    user_id: Optional[str] = None,
    user_role: str = "user",
    auth_lookup: bool = False,
    worker_mode: bool = False,
):
    conn = psycopg2.connect(APP_DB_URL, cursor_factory=RealDictCursor)
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            if auth_lookup:
                cur.execute("SET LOCAL app.auth_lookup = 'true';")
            if worker_mode:
                cur.execute("SET LOCAL app.worker_mode = 'true';")
            if user_id:
                cur.execute("SET LOCAL app.current_user_id = %s;", (user_id,))
            cur.execute("SET LOCAL app.current_user_role = %s;", (user_role,))
            yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def write_audit_log(
    cur,
    action: str,
    outcome: str,
    request_id: str,
    ip_address: str,
    user_id: Optional[str] = None,
    resource: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> None:
    cur.execute(
        """
        INSERT INTO audit_logs (request_id, user_id, action, resource, outcome, ip_address, metadata)
        VALUES (%s, %s, %s, %s, %s, %s, %s);
        """,
        (request_id, user_id, action, resource, outcome, ip_address, Json(metadata or {})),
    )


@app.middleware("http")
async def request_context_and_metrics(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    token = request_id_ctx.set(req_id)
    start = time.perf_counter()
    status_code = 500
    try:
        response: Response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = req_id
        return response
    finally:
        duration = time.perf_counter() - start
        path = request.url.path
        if path != "/metrics":
            route_label = path
            if path.startswith("/api/jobs/") and len(path.split("/")) == 4:
                route_label = "/api/jobs/{id}"
            HTTP_REQUESTS_TOTAL.labels(request.method, route_label, str(status_code)).inc()
            HTTP_REQUEST_DURATION.labels(request.method, route_label).observe(duration)
            if status_code in (401, 403):
                AUTH_FAILURES_TOTAL.labels(f"http_{status_code}").inc()
            logger.info(
                "http_request",
                extra={
                    "extra_fields": {
                        "method": request.method,
                        "path": path,
                        "status": status_code,
                        "latency_ms": round(duration * 1000, 2),
                    }
                },
            )
        request_id_ctx.reset(token)


class LoginRequest(BaseModel):
    email: str
    password: str


class GenerateRequest(BaseModel):
    prompt_summary: str = Field(..., min_length=3, max_length=240)
    idempotency_key: Optional[str] = Field(default=None, max_length=128)
    simulate_failure: bool = Field(default=False)


@app.get("/api/health")
def health() -> Dict[str, str]:
    with db_connection(worker_mode=True) as cur:
        cur.execute("SELECT 1;")
    return {"status": "ok"}


@app.get("/metrics")
def metrics() -> Response:
    # Refresh job status gauges from Postgres
    try:
        with db_connection(worker_mode=True) as cur:
            cur.execute("SELECT status, COUNT(*) AS cnt FROM jobs GROUP BY status;")
            counts = {r["status"]: r["cnt"] for r in cur.fetchall()}
        for s in ("queued", "processing", "succeeded", "failed", "refunded"):
            JOBS_BY_STATUS.labels(status=s).set(counts.get(s, 0))
    except Exception as exc:
        logger.warning("metrics_db_refresh_failed", extra={"extra_fields": {"error": str(exc)}})
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/api/auth/login")
def login(payload: LoginRequest, request: Request) -> Dict[str, Any]:
    req_id = request_id_ctx.get()
    ip_addr = request.client.host if request.client else "unknown"
    with db_connection(auth_lookup=True) as cur:
        cur.execute(
            "SELECT id, email, password_hash, role, credit_balance, reserved_credits FROM users WHERE email = %s;",
            (payload.email.strip().lower(),),
        )
        user = cur.fetchone()
        if not user or not verify_password(payload.password, user["password_hash"]):
            AUTH_FAILURES_TOTAL.labels("invalid_credentials").inc()
            write_audit_log(
                cur, "auth.login", "failure", req_id, ip_addr,
                resource=payload.email.strip().lower(),
            )
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

        write_audit_log(
            cur, "auth.login", "success", req_id, ip_addr,
            user_id=str(user["id"]), resource=user["email"],
        )
        token = create_access_token(str(user["id"]), user["email"], user["role"])
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": {
                "id": str(user["id"]),
                "email": user["email"],
                "role": user["role"],
                "credit_balance": user["credit_balance"],
                "reserved_credits": user["reserved_credits"],
                "available_credits": user["credit_balance"] - user["reserved_credits"],
            },
        }


@app.get("/api/me")
def get_me(current_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    uid = current_user["sub"]
    with db_connection(user_id=uid, user_role=current_user["role"]) as cur:
        cur.execute(
            "SELECT id, email, role, credit_balance, reserved_credits, is_fictional FROM users WHERE id = %s;",
            (uid,),
        )
        user = cur.fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        return {
            "id": str(user["id"]),
            "email": user["email"],
            "role": user["role"],
            "credit_balance": user["credit_balance"],
            "reserved_credits": user["reserved_credits"],
            "available_credits": user["credit_balance"] - user["reserved_credits"],
            "is_fictional": user["is_fictional"],
        }


@app.post("/api/generate", status_code=status.HTTP_202_ACCEPTED)
def generate_video(
    payload: GenerateRequest,
    request: Request,
    idempotency_header: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    """Create an async video generation job and reserve credits atomically."""
    uid = current_user["sub"]
    role = current_user["role"]
    req_id = request_id_ctx.get()
    ip_addr = request.client.host if request.client else "unknown"
    idem_key = (idempotency_header or payload.idempotency_key or str(uuid.uuid4())).strip()

    with db_connection(user_id=uid, user_role=role) as cur:
        # 1. Idempotency check: never double-create or double-reserve on retry
        cur.execute(
            "SELECT id, status, credit_cost, credit_status, created_at FROM jobs WHERE user_id = %s AND idempotency_key = %s;",
            (uid, idem_key),
        )
        existing = cur.fetchone()
        if existing:
            GENERATE_REQUESTS_TOTAL.labels("idempotent_replay").inc()
            return {
                "job_id": str(existing["id"]),
                "status": existing["status"],
                "credit_status": existing["credit_status"],
                "credit_cost": existing["credit_cost"],
                "idempotent_replay": True,
            }

        # 2. Row-level lock on user to prevent race conditions on concurrent requests
        cur.execute(
            "SELECT credit_balance, reserved_credits FROM users WHERE id = %s FOR UPDATE;",
            (uid,),
        )
        user_row = cur.fetchone()
        if not user_row:
            GENERATE_REQUESTS_TOTAL.labels("user_missing").inc()
            raise HTTPException(status_code=404, detail="User not found")

        available = user_row["credit_balance"] - user_row["reserved_credits"]
        if available < CREDIT_COST:
            GENERATE_REQUESTS_TOTAL.labels("insufficient_credits").inc()
            write_audit_log(
                cur, "job.generate", "insufficient_credits", req_id, ip_addr,
                user_id=uid, metadata={"available": available, "required": CREDIT_COST},
            )
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail=f"Insufficient available credits ({available} available, {CREDIT_COST} required).",
            )

        # 3. Reserve credits (do NOT deduct yet; deduct only on worker success!)
        cur.execute(
            "UPDATE users SET reserved_credits = reserved_credits + %s WHERE id = %s;",
            (CREDIT_COST, uid),
        )

        # 4. Create job record
        cur.execute(
            """
            INSERT INTO jobs (
                user_id, idempotency_key, request_id, prompt_summary,
                status, credit_cost, credit_status, max_retries, simulate_failure
            )
            VALUES (%s, %s, %s, %s, 'queued', %s, 'reserved', %s, %s)
            RETURNING id;
            """,
            (uid, idem_key, req_id, payload.prompt_summary, CREDIT_COST, MAX_RETRIES, payload.simulate_failure),
        )
        job_id = str(cur.fetchone()["id"])

        # 5. Append immutable ledger entry
        cur.execute(
            """
            INSERT INTO credit_ledger (user_id, job_id, event_type, amount, idempotency_key, note)
            VALUES (%s, %s, 'reserve', %s, %s, 'Credit hold on job submission');
            """,
            (uid, job_id, CREDIT_COST, f"reserve:{job_id}"),
        )

        write_audit_log(
            cur, "job.generate", "queued", req_id, ip_addr,
            user_id=uid, resource=job_id,
            metadata={"credit_cost": CREDIT_COST, "simulate_failure": payload.simulate_failure},
        )

    # 6. Dispatch Celery task AFTER DB commit so worker sees the committed row
    job_tok = job_id_ctx.set(job_id)
    try:
        async_result = celery_client.send_task(
            "worker.process_video_job",
            args=[job_id, req_id],
            queue="video_jobs",
        )
        with db_connection(worker_mode=True) as cur:
            cur.execute(
                "UPDATE jobs SET celery_task_id = %s, updated_at = NOW() WHERE id = %s;",
                (async_result.id, job_id),
            )
        CREDIT_RESERVATIONS_TOTAL.inc()
        GENERATE_REQUESTS_TOTAL.labels("queued").inc()
        logger.info("job_enqueued", extra={"extra_fields": {"celery_task_id": async_result.id}})
    finally:
        job_id_ctx.reset(job_tok)

    return {
        "job_id": job_id,
        "status": "queued",
        "credit_status": "reserved",
        "credit_cost": CREDIT_COST,
        "request_id": req_id,
        "poll_url": f"/api/jobs/{job_id}",
    }


@app.get("/api/jobs")
def list_jobs(current_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, List[Dict[str, Any]]]:
    uid = current_user["sub"]
    role = current_user["role"]
    with db_connection(user_id=uid, user_role=role) as cur:
        cur.execute(
            """
            SELECT id, user_id, prompt_summary, status, credit_cost, credit_status,
                   retry_count, max_retries, output_url, error_message, request_id,
                   created_at, updated_at, completed_at
            FROM jobs
            ORDER BY created_at DESC
            LIMIT 50;
            """
        )
        rows = cur.fetchall()
    return {"jobs": [{**dict(r), "id": str(r["id"]), "user_id": str(r["user_id"])} for r in rows]}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str, request: Request, current_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """Fetch a single job with strict owner/admin authorization (prevents IDOR)."""
    try:
        uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid job ID format")

    uid = current_user["sub"]
    role = current_user["role"]
    with db_connection(user_id=uid, user_role=role) as cur:
        cur.execute(
            """
            SELECT id, user_id, prompt_summary, status, credit_cost, credit_status,
                   retry_count, max_retries, output_url, error_message, request_id,
                   created_at, updated_at, completed_at
            FROM jobs
            WHERE id = %s;
            """,
            (job_id,),
        )
        job = cur.fetchone()
        if not job:
            # Returns 404 for both non-existent and other users' jobs (no existence oracle)
            raise HTTPException(status_code=404, detail="Job not found")
    return {**dict(job), "id": str(job["id"]), "user_id": str(job["user_id"])}


@app.post("/api/jobs/{job_id}/retry", status_code=status.HTTP_202_ACCEPTED)
def retry_job(job_id: str, request: Request, current_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """Retry a failed job safely without double-charging credits."""
    try:
        uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid job ID format")

    uid = current_user["sub"]
    role = current_user["role"]
    req_id = request_id_ctx.get()

    with db_connection(user_id=uid, user_role=role) as cur:
        cur.execute("SELECT id, user_id, status, credit_status, credit_cost, retry_count, max_retries FROM jobs WHERE id = %s;", (job_id,))
        job = cur.fetchone()
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        if job["status"] != "failed":
            raise HTTPException(status_code=409, detail=f"Only failed jobs can be retried (current: {job['status']})")
        if job["retry_count"] >= job["max_retries"]:
            raise HTTPException(status_code=409, detail="Maximum retry limit reached")

    # Re-reserve ONLY if previously released; never double-charge if already reserved/charged
    with db_connection(worker_mode=True) as cur:
        cur.execute("SELECT credit_balance, reserved_credits FROM users WHERE id = %s FOR UPDATE;", (str(job["user_id"]),))
        urow = cur.fetchone()
        if job["credit_status"] == "released":
            available = urow["credit_balance"] - urow["reserved_credits"]
            if available < job["credit_cost"]:
                raise HTTPException(status_code=402, detail="Insufficient credits to retry job")
            cur.execute("UPDATE users SET reserved_credits = reserved_credits + %s WHERE id = %s;", (job["credit_cost"], str(job["user_id"])))
            cur.execute(
                """
                INSERT INTO credit_ledger (user_id, job_id, event_type, amount, idempotency_key, note)
                VALUES (%s, %s, 'reserve', %s, %s, 'Credit hold on manual retry')
                ON CONFLICT (idempotency_key) DO NOTHING;
                """,
                (str(job["user_id"]), job_id, job["credit_cost"], f"reserve:{job_id}:retry:{job['retry_count'] + 1}"),
            )

        cur.execute(
            """
            UPDATE jobs
            SET status = 'queued',
                credit_status = 'reserved',
                retry_count = retry_count + 1,
                error_message = NULL,
                updated_at = NOW()
            WHERE id = %s;
            """,
            (job_id,),
        )

    celery_client.send_task("worker.process_video_job", args=[job_id, req_id], queue="video_jobs")
    return {"job_id": job_id, "status": "queued", "retry_count": job["retry_count"] + 1}


@app.get("/api/admin/audit-logs")
def admin_audit_logs(
    request: Request,
    admin_user: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, List[Dict[str, Any]]]:
    ADMIN_ACTIONS_TOTAL.labels("view_audit_logs").inc()
    req_id = request_id_ctx.get()
    ip_addr = request.client.host if request.client else "unknown"
    with db_connection(user_id=admin_user["sub"], user_role="admin") as cur:
        write_audit_log(cur, "admin.view_audit_logs", "success", req_id, ip_addr, user_id=admin_user["sub"])
        cur.execute(
            """
            SELECT id, request_id, user_id, action, resource, outcome, ip_address, metadata, created_at
            FROM audit_logs
            ORDER BY created_at DESC
            LIMIT 100;
            """
        )
        rows = cur.fetchall()
    return {"audit_logs": [{**dict(r), "id": str(r["id"])} for r in rows]}
