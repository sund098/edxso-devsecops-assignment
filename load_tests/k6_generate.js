// k6 load test: simulates 50 concurrent users creating video generation jobs.
// Run locally against your own Docker Compose stack ONLY:
//   SEED_USER_PASSWORD=... k6 run load_tests/k6_generate.js

import http from "k6/http";
import { check, sleep } from "k6";

const BASE_URL = __ENV.BASE_URL || "http://127.0.0.1:8080";
const EMAIL = __ENV.TEST_EMAIL || "alice.fictional@edxso-test.local";
const PASSWORD = __ENV.SEED_USER_PASSWORD || "CHANGE_ME_FICTIONAL_TEST_PASSWORD";

export const options = {
  stages: [
    { duration: "15s", target: 25 },
    { duration: "30s", target: 50 },
    { duration: "15s", target: 0 },
  ],
  thresholds: {
    http_req_duration: ["p(95)<1000"],
    http_req_failed: ["rate<0.05"],
  },
};

export function setup() {
  const loginRes = http.post(
    `${BASE_URL}/api/auth/login`,
    JSON.stringify({ email: EMAIL, password: PASSWORD }),
    { headers: { "Content-Type": "application/json" } }
  );
  check(loginRes, { "setup login ok": (r) => r.status === 200 });
  return { token: loginRes.json("access_token") };
}

export default function (data) {
  const headers = {
    "Content-Type": "application/json",
    Authorization: `Bearer ${data.token}`,
    "Idempotency-Key": `k6-${__VU}-${__ITER}-${Date.now()}`,
  };

  const payload = JSON.stringify({
    prompt_summary: `Load test ad VU=${__VU} iter=${__ITER}`,
    simulate_failure: false,
  });

  const res = http.post(`${BASE_URL}/api/generate`, payload, { headers });
  check(res, {
    "accepted or rate-limited or credits exhausted": (r) =>
      [202, 402, 429].includes(r.status),
  });

  if (res.status === 202) {
    const jobId = res.json("job_id");
    const pollRes = http.get(`${BASE_URL}/api/jobs/${jobId}`, { headers });
    check(pollRes, { "poll status 200": (r) => r.status === 200 });
  }

  sleep(1);
}
