"""Locust load test — 100 concurrent users, P95 < 60s, 0% error rate.

PRD Section 26 DoD:
  - 100 concurrent users
  - 0% error rate
  - POST /jobs → result in P95 < 60s

Usage:
    locust -f tests/load/locustfile.py --host=http://localhost:8000 \
           --users=100 --spawn-rate=10 --run-time=5m --headless \
           --csv=tests/load/results

For CI/CD, a successful run produces results_stats.csv with
  - 95th percentile < 60000ms for POST /jobs
  - 0 failure count across all requests

Environment variables:
    LOAD_TEST_SECRET   JWT secret (default: dev_secret_change_in_production)
    LOAD_TEST_TENANT   Tenant UUID (default: auto-generated UUID)
"""
from __future__ import annotations

import os
import uuid

from locust import HttpUser, between, task

# ── Auth helpers ───────────────────────────────────────────────────────────────

_SECRET = os.getenv('LOAD_TEST_SECRET', 'dev_secret_change_in_production')
_TENANT = os.getenv('LOAD_TEST_TENANT', str(uuid.uuid4()))


def _make_token() -> str:
    from gst_ia_api.auth import create_access_token
    return create_access_token(_TENANT, plan='professional', secret_key=_SECRET)


# ── User behaviour ─────────────────────────────────────────────────────────────

class GSTIAUser(HttpUser):
    """Simulates a CA firm submitting and polling jobs.

    Wait 1–3 seconds between tasks to model realistic API usage.
    """
    wait_time = between(1, 3)

    def on_start(self) -> None:
        token = _make_token()
        self.client.headers.update({'Authorization': f'Bearer {token}'})
        self._submitted: list[str] = []

    @task(3)
    def submit_job(self) -> None:
        """POST /jobs — primary load-bearing operation."""
        resp = self.client.post(
            '/jobs',
            json={
                'tenant_id': _TENANT,
                'client_id': str(uuid.uuid4()),
                'task_type': 'GSTR2B_RECONCILE',
            },
            name='POST /jobs',
        )
        if resp.status_code == 202:
            job_id = resp.json().get('job_id')
            if job_id:
                self._submitted.append(job_id)

    @task(1)
    def poll_job(self) -> None:
        """GET /jobs/{id} — status polling."""
        if not self._submitted:
            return
        job_id = self._submitted[-1]
        self.client.get(f'/jobs/{job_id}', name='GET /jobs/{id}')

    @task(1)
    def health_check(self) -> None:
        """GET /health — liveness, should always be fast."""
        self.client.get('/health', name='GET /health')
