"""Seed database with synthetic, clearly fictional test accounts.
Run using OWNER_DATABASE_URL so edxso_app remains least-privileged.
"""
import os
import sys
import bcrypt
import psycopg2

FICTIONAL_USERS = [
    ("alice.fictional@edxso-test.local", "user", 100),
    ("bob.fictional@edxso-test.local", "user", 100),
    ("admin.fictional@edxso-test.local", "admin", 500),
]


def main() -> None:
    db_url = os.environ.get("OWNER_DATABASE_URL")
    seed_password = os.environ.get("SEED_USER_PASSWORD")
    app_db_password = os.environ.get("APP_DB_PASSWORD")

    if not db_url or not seed_password:
        print("ERROR: OWNER_DATABASE_URL and SEED_USER_PASSWORD must be set.", file=sys.stderr)
        sys.exit(1)

    pw_hash = bcrypt.hashpw(seed_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    conn = psycopg2.connect(db_url)
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            # Align app role password from environment secret
            if app_db_password:
                cur.execute(
                    "ALTER ROLE edxso_app WITH PASSWORD %s;",
                    (app_db_password,),
                )

            for email, role, credits in FICTIONAL_USERS:
                cur.execute(
                    """
                    INSERT INTO users (email, password_hash, role, credit_balance, reserved_credits, is_fictional)
                    VALUES (%s, %s, %s, %s, 0, TRUE)
                    ON CONFLICT (email) DO NOTHING
                    RETURNING id;
                    """,
                    (email, pw_hash, role, credits),
                )
                row = cur.fetchone()
                if row:
                    user_id = row[0]
                    cur.execute(
                        """
                        INSERT INTO credit_ledger (user_id, event_type, amount, idempotency_key, note)
                        VALUES (%s, 'grant', %s, %s, 'Initial fictional test credit grant')
                        ON CONFLICT (idempotency_key) DO NOTHING;
                        """,
                        (user_id, credits, f"seed-grant:{email}"),
                    )
                    print(f"Seeded fictional {role}: {email} ({credits} credits)")
                else:
                    print(f"Already exists: {email}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
