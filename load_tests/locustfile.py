"""Locust load test: simulates 50 concurrent users creating async jobs.

Run locally against your own Docker Compose stack ONLY:
    SEED_USER_PASSWORD=... locust -f load_tests/locustfile.py \
        --host=http://127.0.0.1:8080 --users 50 --spawn-rate 10 --run-time 1m --headless
"""
import os
import uuid
from locust import HttpUser, between, task


class StudioUser(HttpUser):
    wait_time = between(0.5, 2.0)

    def on_start(self):
        email = os.environ.get("TEST_EMAIL", "alice.fictional@edxso-test.local")
        password = os.environ.get("SEED_USER_PASSWORD", "CHANGE_ME_FICTIONAL_TEST_PASSWORD")
        res = self.client.post("/api/auth/login", json={"email": email, "password": password})
        if res.status_code == 200:
            self.token = res.json().get("access_token", "")
            self.headers = {"Authorization": f"Bearer {self.token}"}
        else:
            self.token = ""
            self.headers = {}

    @task(3)
    def generate_and_poll(self):
        if not self.token:
            return
        headers = {**self.headers, "Idempotency-Key": str(uuid.uuid4())}
        with self.client.post(
            "/api/generate",
            json={"prompt_summary": "Locust synthetic video ad request", "simulate_failure": False},
            headers=headers,
            catch_response=True,
        ) as resp:
            if resp.status_code in (202, 402, 429):
                resp.success()
                if resp.status_code == 202:
                    job_id = resp.json().get("job_id")
                    self.client.get(f"/api/jobs/{job_id}", headers=self.headers, name="/api/jobs/{id}")
            else:
                resp.failure(f"Unexpected status {resp.status_code}: {resp.text[:120]}")

    @task(1)
    def check_balance(self):
        if not self.token:
            return
        self.client.get("/api/me", headers=self.headers)
