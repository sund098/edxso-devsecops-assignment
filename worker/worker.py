"""EDXSO AI Content Studio — Celery Background Worker.
Simulates 30-90 second video ad generation with safe credit handling:
- Credits remain reserved during execution
- Deducted (committed) ONLY on success
- Released (never charged) on permanent failure
- Idempotent ledger keys guarantee retries NEVER double-charge
"""
import json
import logging
import os
import random
import sys
import time
from datetime import datetime, timezone

import psycopg2
from celery import Celery
from psycopg2.extras import RealDictCursor


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname.lower(),
            "service": "worker",
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            payload.update(extra)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(JsonFormatter())
logger = logging.getLogger("edxso.worker")
logger.handlers.clear()
logger.addHandler(handler)
logger.setLevel(getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO))

REDIS_URL = os.environ["REDIS_URL"]
APP_DB_URL = os.environ["APP_DB_URL"]
MIN_DURATION = int(os.environ.get("JOB_MIN_DURATION_SECONDS", "30"))
MAX_DURATION = int(os.environ.get("JOB_MAX_DURATION_SECONDS", "45"))

celery_app = Celery("edxso_tasks", broker=REDIS_URL, backend=REDIS_URL)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
)


def _get_conn():
    conn = psycopg2.connect(APP_DB_URL, cursor_factory=RealDictCursor)
    conn.autocommit = False
    return conn


def commit_credits_on_success(cur, job_id: str, user_id: str, cost: int, output_url: str) -> None:
    """Atomically deduct reserved credits and mark job succeeded (idempotent)."""
    cur.execute(
        "SELECT status, credit_status FROM jobs WHERE id = %s FOR UPDATE;",
        (job_id,),
    )
    row = cur.fetchone()
    if not row or row["credit_status"] == "charged":
        return  # Already committed — safe against duplicate task delivery

    cur.execute(
        "SELECT credit_balance, reserved_credits FROM users WHERE id = %s FOR UPDATE;",
        (user_id,),
    )
    cur.execute(
        """
        UPDATE users
        SET credit_balance = credit_balance - %s,
            reserved_credits = GREATEST(reserved_credits - %s, 0)
        WHERE id = %s;
        """,
        (cost, cost, user_id),
    )
    cur.execute(
        """
        UPDATE jobs
        SET status = 'succeeded',
            credit_status = 'charged',
            output_url = %s,
            error_message = NULL,
            updated_at = NOW(),
            completed_at = NOW()
        WHERE id = %s;
        """,
        (output_url, job_id),
    )
    cur.execute(
        """
        INSERT INTO credit_ledger (user_id, job_id, event_type, amount, idempotency_key, note)
        VALUES (%s, %s, 'commit', %s, %s, 'Credits deducted after successful generation')
        ON CONFLICT (idempotency_key) DO NOTHING;
        """,
        (user_id, job_id, -cost, f"commit:{job_id}"),
    )


def release_credits_on_failure(cur, job_id: str, user_id: str, cost: int, error_msg: str) -> None:
    """Atomically release reserved credits without charging the user (idempotent)."""
    cur.execute(
        "SELECT credit_status FROM jobs WHERE id = %s FOR UPDATE;",
        (job_id,),
    )
    row = cur.fetchone()
    if not row or row["credit_status"] in ("charged", "released"):
        return

    cur.execute(
        "SELECT reserved_credits FROM users WHERE id = %s FOR UPDATE;",
        (user_id,),
    )
    cur.execute(
        "UPDATE users SET reserved_credits = GREATEST(reserved_credits - %s, 0) WHERE id = %s;",
        (cost, user_id),
    )
    cur.execute(
        """
        UPDATE jobs
        SET status = 'failed',
            credit_status = 'released',
            error_message = %s,
            updated_at = NOW(),
            completed_at = NOW()
        WHERE id = %s;
        """,
        (error_msg[:500], job_id),
    )
    cur.execute(
        """
        INSERT INTO credit_ledger (user_id, job_id, event_type, amount, idempotency_key, note)
        VALUES (%s, %s, 'release', %s, %s, 'Credit hold released after permanent failure')
        ON CONFLICT (idempotency_key) DO NOTHING;
        """,
        (user_id, job_id, cost, f"release:{job_id}"),
    )


@celery_app.task(name="worker.process_video_job", bind=True, max_retries=2, default_retry_delay=5)
def process_video_job(self, job_id: str, request_id: str = "") -> dict:
    logger.info(
        "job_started",
        extra={"extra_fields": {"job_id": job_id, "request_id": request_id, "attempt": self.request.retries + 1}},
    )

    conn = _get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL app.worker_mode = 'true';")
            cur.execute(
                "SELECT id, user_id, status, credit_cost, simulate_failure FROM jobs WHERE id = %s FOR UPDATE;",
                (job_id,),
            )
            job = cur.fetchone()
            if not job:
                logger.error("job_not_found", extra={"extra_fields": {"job_id": job_id, "request_id": request_id}})
                conn.rollback()
                return {"status": "missing"}
            if job["status"] == "succeeded":
                conn.rollback()
                return {"status": "already_succeeded"}

            user_id = str(job["user_id"])
            cost = int(job["credit_cost"])
            simulate_failure = bool(job["simulate_failure"])

            cur.execute(
                "UPDATE jobs SET status = 'processing', updated_at = NOW() WHERE id = %s;",
                (job_id,),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        conn.close()
        raise

    # Simulate long-running AI video generation (30-90s configurable)
    duration = random.randint(MIN_DURATION, max(MIN_DURATION, MAX_DURATION))
    try:
        if simulate_failure:
            time.sleep(min(duration, 5))
            raise RuntimeError("Simulated upstream rendering engine failure (safe credit release test)")
        time.sleep(duration)
        output_url = f"https://fictional-cdn.edxso-test.local/renders/{job_id}.mp4"

        with conn.cursor() as cur:
            cur.execute("SET LOCAL app.worker_mode = 'true';")
            commit_credits_on_success(cur, job_id, user_id, cost, output_url)
        conn.commit()
        logger.info(
            "job_succeeded",
            extra={"extra_fields": {"job_id": job_id, "request_id": request_id, "duration_s": duration}},
        )
        return {"status": "succeeded", "job_id": job_id, "duration_s": duration}
    except Exception as exc:
        conn.rollback()
        if self.request.retries < self.max_retries and not simulate_failure:
            logger.warning(
                "job_retrying",
                extra={"extra_fields": {"job_id": job_id, "request_id": request_id, "error": str(exc)}},
            )
            raise self.retry(exc=exc)

        with conn.cursor() as cur:
            cur.execute("SET LOCAL app.worker_mode = 'true';")
            release_credits_on_failure(cur, job_id, user_id, cost, str(exc))
        conn.commit()
        logger.error(
            "job_failed_credits_released",
            extra={"extra_fields": {"job_id": job_id, "request_id": request_id, "error": str(exc)}},
        )
        return {"status": "failed", "job_id": job_id, "credit_status": "released"}
    finally:
        conn.close()
