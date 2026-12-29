"""Automated security verification against YOUR OWN local demo stack ONLY.
Tests:
1. Unauthenticated access blocked (401)
2. Cross-user IDOR blocked via RBAC + Postgres RLS (404)
3. Non-admin RBAC escalation blocked (403)
4. Hardcoded localhost:8000 / secret patterns absent in frontend bundle
5. Internal /metrics endpoint blocked at Nginx edge (403)
6. Security headers present on frontend response

Usage:
    SEED_USER_PASSWORD=... python3 security/security_checks.py --base-url http://127.0.0.1:8080
"""
import argparse
import os
import re
import sys
import urllib.error
import urllib.request
import json

SECRET_PATTERNS = [
    (r"AKIA[0-9A-Z]{16}", "AWS Access Key"),
    (r"sk-[a-zA-Z0-9]{20,}", "API Secret Key"),
    (r"BEGIN (RSA|EC|PRIVATE) KEY", "Private Key"),
    (r"localhost:8000", "Hardcoded local API endpoint"),
    (r"JWT_SECRET_KEY\s*=", "JWT secret assignment"),
]


def http_req(url: str, method: str = "GET", data: dict | None = None, headers: dict | None = None):
    hdrs = headers.copy() if headers else {}
    body = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", errors="replace")


def login(base_url: str, email: str, password: str) -> str:
    status, _, body = http_req(f"{base_url}/api/auth/login", "POST", {"email": email, "password": password})
    if status != 200:
        raise RuntimeError(f"Login failed for {email}: HTTP {status} {body}")
    return json.loads(body)["access_token"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    password = os.environ.get("SEED_USER_PASSWORD")

    results = []

    def record(name: str, passed: bool, detail: str):
        results.append((name, passed, detail))
        print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}")

    # 1. Security headers & bundle inspection
    st, hdrs, html = http_req(f"{base}/")
    hdr_keys = {k.lower() for k in hdrs.keys()}
    record(
        "Security Headers",
        {"x-content-type-options", "x-frame-options", "content-security-policy"}.issubset(hdr_keys),
        f"Present headers: {sorted(hdr_keys & {'x-content-type-options', 'x-frame-options', 'content-security-policy', 'referrer-policy'})}",
    )

    _, _, js = http_req(f"{base}/app.js")
    leaks = []
    for pat, label in SECRET_PATTERNS:
        if re.search(pat, html + "\n" + js):
            leaks.append(label)
    record("Frontend Bundle Hygiene", len(leaks) == 0, "Clean" if not leaks else f"Found: {leaks}")

    # 2. Internal /metrics blocked at edge
    st, _, _ = http_req(f"{base}/metrics")
    record("Metrics Endpoint Protected", st == 403, f"HTTP {st} (expected 403)")

    # 3. Unauthenticated API rejected
    st, _, _ = http_req(f"{base}/api/jobs")
    record("Unauthenticated /api/jobs Blocked", st == 401, f"HTTP {st} (expected 401)")

    if not password:
        print("\nNOTE: Set SEED_USER_PASSWORD to also run authenticated IDOR & RBAC tests.")
        return

    # 4. Login as fictional Alice & Bob
    alice_token = login(base, "alice.fictional@edxso-test.local", password)
    bob_token = login(base, "bob.fictional@edxso-test.local", password)

    # Create a job as Alice
    st, _, body = http_req(
        f"{base}/api/generate",
        "POST",
        {"prompt_summary": "IDOR ownership verification job", "simulate_failure": True},
        {"Authorization": f"Bearer {alice_token}"},
    )
    if st == 202:
        alice_job_id = json.loads(body)["job_id"]
        # Bob tries to read Alice's job -> MUST be 404 (RLS + owner isolation)
        st_bob, _, _ = http_req(
            f"{base}/api/jobs/{alice_job_id}",
            "GET",
            headers={"Authorization": f"Bearer {bob_token}"},
        )
        record("Cross-User IDOR Blocked (Bob -> Alice job)", st_bob == 404, f"HTTP {st_bob} (expected 404)")
    else:
        record("Cross-User IDOR Blocked", False, f"Could not create test job as Alice (HTTP {st})")

    # 5. Non-admin RBAC escalation blocked
    st_admin, _, _ = http_req(
        f"{base}/api/admin/audit-logs",
        "GET",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    record("Admin RBAC Blocked for Normal User", st_admin == 403, f"HTTP {st_admin} (expected 403)")

    failed = [r for r in results if not r[1]]
    print(f"\nSummary: {len(results) - len(failed)}/{len(results)} checks passed.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
