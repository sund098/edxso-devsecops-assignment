"""Reconcile abandoned or stuck jobs whose credits remain reserved.
Safe to run repeatedly (idempotent via credit_ledger.idempotency_key).

Usage:
    OWNER_DATABASE_URL=... python3 scripts/reconcile_credits.py [--dry-run] [--stale-minutes 10]
"""
import argparse
import os
import sys
import psycopg2
from psycopg2.extras import RealDictCursor


def main() -> None:
    parser = argparse.ArgumentParser(description="Reconcile stuck reserved credits.")
    parser.add_argument("--dry-run", action="store_true", help="Report only, make no DB changes")
    parser.add_argument("--stale-minutes", type=int, default=10, help="Minutes before a queued/processing job is considered stuck")
    args = parser.parse_args()

    db_url = os.environ.get("OWNER_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not db_url:
        print("ERROR: Set OWNER_DATABASE_URL or DATABASE_URL.", file=sys.stderr)
        sys.exit(1)

    conn = psycopg2.connect(db_url, cursor_factory=RealDictCursor)
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL app.worker_mode = 'true';")
            cur.execute(
                """
                SELECT id, user_id, credit_cost, status, updated_at
                FROM jobs
                WHERE status IN ('queued', 'processing')
                  AND credit_status = 'reserved'
                  AND updated_at < NOW() - (%s || ' minutes')::interval
                ORDER BY updated_at ASC
                FOR UPDATE;
                """,
                (args.stale_minutes,),
            )
            stuck = cur.fetchall()
            print(f"Found {len(stuck)} stuck job(s) older than {args.stale_minutes} minutes.")

            for job in stuck:
                print(f" - job={job['id']} user={job['user_id']} status={job['status']} cost={job['credit_cost']} updated={job['updated_at']}")
                if args.dry_run:
                    continue

                cur.execute(
                    "UPDATE users SET reserved_credits = GREATEST(reserved_credits - %s, 0) WHERE id = %s;",
                    (job["credit_cost"], job["user_id"]),
                )
                cur.execute(
                    """
                    UPDATE jobs
                    SET status = 'refunded',
                        credit_status = 'released',
                        error_message = 'Automatically reconciled: job exceeded stale timeout',
                        updated_at = NOW(),
                        completed_at = NOW()
                    WHERE id = %s;
                    """,
                    (job["id"],),
                )
                cur.execute(
                    """
                    INSERT INTO credit_ledger (user_id, job_id, event_type, amount, idempotency_key, note)
                    VALUES (%s, %s, 'refund', %s, %s, 'Automated reconciliation refund for stuck job')
                    ON CONFLICT (idempotency_key) DO NOTHING;
                    """,
                    (job["user_id"], job["id"], job["credit_cost"], f"reconcile-refund:{job['id']}"),
                )

        if args.dry_run:
            conn.rollback()
            print("Dry-run complete. No changes committed.")
        else:
            conn.commit()
            print("Reconciliation committed successfully.")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
