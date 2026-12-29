"""Controlled scraping / rate-limit verification against YOUR OWN local demo stack ONLY.
Never run this against third-party websites or EDXSO production systems.

Usage:
    python3 security/scraping_test.py --base-url http://127.0.0.1:8080 --requests 40
"""
import argparse
import collections
import concurrent.futures
import time
import urllib.error
import urllib.request


def fetch(url: str, user_agent: str) -> int:
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--requests", type=int, default=40)
    parser.add_argument("--concurrency", type=int, default=10)
    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    # Test 1: Blocked known scanner User-Agent
    ua_status = fetch(f"{base}/api/health", "sqlmap/1.7")
    print(f"Test 1 (Blocked scanner UA 'sqlmap/1.7'): HTTP {ua_status} (expected 403)")

    # Test 2: Burst API access to trigger Nginx rate limiting (429)
    print(f"\nTest 2: Sending {args.requests} rapid requests to {base}/api/health (concurrency={args.concurrency})...")
    start = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as ex:
        statuses = list(ex.map(lambda _: fetch(f"{base}/api/health", "edxso-local-scraper-test/1.0"), range(args.requests)))
    elapsed = time.perf_counter() - start
    counts = collections.Counter(statuses)
    print(f"Completed in {elapsed:.2f}s | Status counts: {dict(counts)}")
    if counts.get(429, 0) > 0:
        print("MITIGATED: Rate limiter returned HTTP 429 for excess burst traffic.")
    else:
        print("NOTE: No 429 returned; increase --requests or lower nginx rate limit zone.")


if __name__ == "__main__":
    main()
