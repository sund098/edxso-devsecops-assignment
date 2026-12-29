# Core Evaluation Question — Evaluating & Reducing Risk from AI Browser Agents and Unauthorized Users

> **Question (Assignment Page 5):**  
> *"If an AI browser agent or an unauthorized user interacts with a web application, how would you determine what they can see, what they can access, what they can extract and what controls would reduce that risk?"*

## 1. Determining What They Can **See** (Client-Side & Unauthenticated Surface)
An AI browser agent sees everything rendered in the DOM, loaded in static assets, or returned in network responses — just like a human opening DevTools:
- **Map the public surface:** Inspect all unauthenticated routes, API docs (`/docs`, `/openapi.json`), JS bundles, source maps, and HTTP response headers.
- **Check bundle hygiene:** Search compiled JavaScript/HTML for true secrets (API keys, private tokens), internal URLs (`localhost:8000`, staging hosts), proprietary prompts, and business/pricing rules. Distinguish safe **public config** (e.g., `/api` base path) from **true secrets**.
- **Verify exposed metadata:** Ensure operational endpoints like `/metrics` and stack traces are never publicly reachable.

## 2. Determining What They Can **Access** (Authentication & Authorization)
- **Test role boundaries:** Attempt unauthenticated calls to every API endpoint (must return `401`).
- **Test horizontal privilege escalation (IDOR):** Authenticate as fictional User A and User B; attempt to read, poll, or retry User A's job IDs using User B's token (must return `404` without confirming whether the ID exists).
- **Test vertical privilege escalation (RBAC):** Attempt admin routes (`/api/admin/audit-logs`) with a standard user token (must return `403`).
- **Audit database & storage permissions:** Verify the app connects using a least-privilege DB role (`NOBYPASSRLS`) with Row Level Security policies active, and confirm object storage buckets are private with ownership-checked signed URLs.

## 3. Determining What They Can **Extract** (Data & IP Exfiltration Risk)
- **Measure API data minimization:** Check whether responses leak unnecessary internal fields (password hashes, internal IDs, full prompts, other users' emails, provider credentials).
- **Run controlled rate/scraping tests:** Simulate high-rate requests and sequential/bulk pagination against **your own demo content** (`security/scraping_test.py`) to verify detection (`AbnormalApiRequestVolume` alert) and throttling (`HTTP 429`).
- **Recognize AI browser agent behavior:** Unlike naive `curl` scrapers, an AI browser agent drives a real browser with valid JS execution, human-like clicks, and possibly an authenticated session — so User-Agent blocks and basic bot challenges **alone will not stop it**.

## 4. Controls That Reduce the Risk (Layered Defense-in-Depth)
1. **Keep IP & Secrets Strictly Server-Side:** Never ship proprietary prompts, model credentials, or pricing logic to the browser bundle. Enforce CI secret scanning (Gitleaks) and `localhost:8000` checks.
2. **Enforce Authorization at Every Layer:** API RBAC checks **plus** PostgreSQL Row Level Security (`SET LOCAL app.current_user_id`), short-lived JWTs, and private object storage with short-lived signed URLs.
3. **Per-User Quotas & Safe Billing (Not Just IP Limits):** Atomic credit reservation (`reserve → commit-on-success`) and per-user rate/job caps stop authenticated agents from extracting value even through rotating residential proxies.
4. **Edge Protection & Headers:** Cloudflare WAF + Bot Fight Mode + Nginx rate limits (`429`) + strict CSP (`connect-src 'self'`) stop naive scraping and unintended cross-origin calls.
5. **Visibility & Rapid Response:** Structured JSON logs with `request_id`/`job_id`, immutable `audit_logs`, and Prometheus security alerts (`RepeatedAuthFailures`, `AbnormalApiRequestVolume`, `UnexpectedAdminActivity`) detect low-and-slow or anomalous extraction early.
