# Cloudflare Edge Security Configuration (Free Tier Blueprint)

In addition to the local **Nginx** edge proxy (`nginx/nginx.conf`), production deployments should sit behind **Cloudflare** (free tier) with the following WAF rules, rate limits, and bot protections.

## 1. Recommended Cloudflare Rules (Free Tier)

### A. Rate Limiting Rule (API Generation Endpoint)
- **Match:** `(http.request.uri.path eq "/api/generate" and http.request.method eq "POST")`
- **Threshold:** `10 requests / 60 seconds` per IP
- **Action:** `Block` for 1 minute (returns HTTP `429`)
- **Purpose:** Prevents automated credit draining and queue flooding.

### B. Rate Limiting / Challenge (Authentication Endpoint)
- **Match:** `(http.request.uri.path eq "/api/auth/login" and http.request.method eq "POST")`
- **Threshold:** `5 requests / 60 seconds` per IP
- **Action:** `Managed Challenge` or `Block` for 5 minutes
- **Purpose:** Mitigates brute-force and credential stuffing.

### C. Custom WAF Rule (Block Internal/Sensitive Paths & Scanner Tools)
- **Match:** `(http.request.uri.path in {"/metrics" "/.env" "/.git/config" "/docs" "/openapi.json"}) or (lower(http.user_agent) contains "sqlmap") or (lower(http.user_agent) contains "nikto")`
- **Action:** `Block` (returns HTTP `403`)

### D. Bot Fight Mode (Free Tier)
- Enable **Bot Fight Mode** under *Security -> Bots* to challenge obvious automated scrapers and headless clients without legitimate browser telemetry.

## 2. What Edge Controls CAN and CANNOT Stop

| Control | What It CAN Stop | What It CANNOT Stop |
|---|---|---|
| **WAF Path/UA Rules** | Known scanners, direct hits to `/.env`, `/metrics`, common injection signatures | Authenticated users abusing valid API contracts; spoofed User-Agents |
| **IP Rate Limiting** | High-rate bursts from a single IP, simple scraping loops, naive DoS | Distributed botnets rotating residential proxies; slow "low-and-slow" scraping |
| **Bot Fight Mode / Managed Challenge** | Simple scripts (`curl`, Python `requests`), basic headless browsers | Authenticated human users; advanced AI browser agents running in real browsers |
| **CSP & Security Headers** | Clickjacking, basic XSS injection vectors, unintended framing | Server-side authorization bugs (IDOR), weak RLS, business-logic flaws |

## 3. Defense-in-Depth Principle
Because edge controls **cannot** stop authenticated low-and-slow extraction or AI browser agents driving real browsers, the application **must** enforce:
- Strict **owner-based RBAC + PostgreSQL RLS** (Task 6)
- **Per-user** quotas & credit reservations (not just per-IP!)
- **Server-side proprietary logic** (never ship prompts, pricing rules, or model keys in the JS bundle)
- **Audit logs + Prometheus security alerts** (Task 7)
