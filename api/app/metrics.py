"""Prometheus metrics for API traffic, latency, auth, and job tracking."""
from prometheus_client import Counter, Gauge, Histogram

HTTP_REQUESTS_TOTAL = Counter(
    "edxso_http_requests_total",
    "Total HTTP requests handled by API",
    ["method", "path", "status"],
)

HTTP_REQUEST_DURATION = Histogram(
    "edxso_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

GENERATE_REQUESTS_TOTAL = Counter(
    "edxso_generate_requests_total",
    "Total /api/generate attempts by outcome",
    ["outcome"],
)

AUTH_FAILURES_TOTAL = Counter(
    "edxso_auth_failures_total",
    "Total authentication or authorization failures",
    ["reason"],
)

ADMIN_ACTIONS_TOTAL = Counter(
    "edxso_admin_actions_total",
    "Total admin endpoint invocations",
    ["action"],
)

JOBS_BY_STATUS = Gauge(
    "edxso_jobs_by_status",
    "Current count of jobs grouped by status from PostgreSQL",
    ["status"],
)

CREDIT_RESERVATIONS_TOTAL = Counter(
    "edxso_credit_reservations_total",
    "Total credit reservations created",
)

CREDIT_RELEASES_TOTAL = Counter(
    "edxso_credit_releases_total",
    "Total credit reservations released due to failure/reconciliation",
)
