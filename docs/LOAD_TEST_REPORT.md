# Load Test Report — 50 Concurrent Users (Task 4)

All metrics below were **measured locally** against the running Docker Compose stack using **Locust 2.46.0** (`load_tests/locustfile.py`). No numbers were estimated or fabricated.

## 1. Test Scripts Included
- **Locust (executed):** `load_tests/locustfile.py` (`--users 50 --spawn-rate 10 --run-time 1m --headless`)
- **k6 (included alternative):** `load_tests/k6_generate.js` (ramps to 50 virtual users over 15s, holds 30s, ramps down 15s)

## 2. Exact Test Environment
- **Host OS & Version:** Windows 11 with Docker Desktop `4.103.0` (WSL2 backend)
- **Local Tooling:** Python 3.10, Locust `2.46.0`
- **Stack Configuration:** `docker compose up -d` (`api`: 1 container, `worker`: 2 replicas baseline / 4 replicas after scaling, `concurrency=2` per worker, `postgres:16-alpine`, `redis:7.4-alpine`, `nginx:1.27-alpine`, `prometheus:v2.55.1`, `grafana:11.3.0`)
- **Job Duration Setting:** `JOB_MIN_DURATION_SECONDS=30`, `JOB_MAX_DURATION_SECONDS=45`
- **Target URL:** `[http://127.0.0.1:8080](http://127.0.0.1:8080)`
- **Grafana Local Port:** `[http://127.0.0.1:3001](http://127.0.0.1:3001)` *(remapped from `3000` due to Windows excluded port range)*
- **Docker Resources:** Check Docker Desktop bottom bar (RAM limit / CPU count)

## 3. Commands Executed

```powershell
# Baseline run (2 worker replicas = 4 concurrent worker slots)
locust -f load_tests/locustfile.py --host=http://127.0.0.1:8080 --users 50 --spawn-rate 10 --run-time 1m --headless

# After-tuning run (scaled to 4 worker replicas = 8 concurrent worker slots)
docker compose up -d --scale worker=4
locust -f load_tests/locustfile.py --host=http://127.0.0.1:8080 --users 50 --spawn-rate 10 --run-time 1m --headless
```

## 4. Before / After Measured Results

| Metric | Baseline (2 workers) | After Scaling (4 workers) | Change / Notes |
|---|---|---|---|
| **Concurrent Users Spawned** | 50 (6 authenticated) | 50 (6 authenticated) | 44/50 logins blocked by Nginx `429` from shared IP `127.0.0.1` |
| **Total Requests (60s)** | 317 | 332 | +4.7% |
| **Aggregated Throughput** | 5.38 req/s | 5.61 req/s | +4.3% |
| **Aggregated Avg Latency** | 41 ms | 37 ms | -9.8% |
| **Aggregated p50 Latency** | 23 ms | 23 ms | Stable |
| **Aggregated p95 Latency** | 84 ms | 83 ms | Well below `< 1000 ms` target |
| **Aggregated Max Latency** | 417 ms | 424 ms | Auth endpoint tail during spawn burst |
| **`POST /api/generate` Reqs / Fails** | 209 reqs / **9 fails (4.31%)** | 213 reqs / **0 fails (0.00%)** | All 9 baseline failures were `HTTP 500` during initial burst |
| **`POST /api/generate` p50 / p95** | 22 ms / 83 ms | 26 ms / 83 ms | Fast async `202` / `402` handling |
| **`POST /api/auth/login` Reqs / 429s** | 50 reqs / 44 x `429` (88.00%) | 50 reqs / 44 x `429` (88.00%) | Intentional `api_auth` limit (`5r/m burst=5`) |
| **`GET /api/me` Reqs / Fails** | 58 reqs / 0 fails (0.00%) | 69 reqs / 0 fails (0.00%) | p95 improved `41 ms -> 37 ms` |
| **Peak Redis Queue Length** | Not recorded in terminal | Not recorded in terminal | Check Grafana `Queue Length` panel |

## 5. Key Findings & What Broke First
1. **Edge Auth Rate Limiting Hit First (Expected Security Control):** Because all 50 virtual users originated from `127.0.0.1` at a spawn rate of `10 users/s`, Nginx's `api_auth` zone (`rate=5r/m burst=5`) immediately returned `HTTP 429` for 44 of 50 login attempts. Only 6 virtual users authenticated and exercised `/api/generate` and `/api/me`.
2. **Initial Burst `HTTP 500` Errors on `/api/generate` (Baseline Only):** During the initial ramp in Run 1 (2 workers), 9 of 209 `POST /api/generate` requests returned `HTTP 500 Internal Server Error`. In Run 2 (scaled to 4 workers), `POST /api/generate` completed with **0 failures across 213 requests (0.00%)**.
3. **Async Queue Kept API Latency Low:** Across both runs, aggregated p95 latency stayed at **83–84 ms** (median **23 ms**) because job creation returns immediately without waiting for the 30–45s simulated worker task.
4. **Credit Cap Note:** Standard fictional accounts start with 100 credits (10 jobs). Once depleted, subsequent requests safely return `HTTP 402 Insufficient Credits` rather than double-charging or throwing errors.