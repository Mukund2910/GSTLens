"""Integration tests for webhook delivery (Phase 13).

Tests job-completion → webhook fired to a mock HTTP server, using
FastAPI's TestClient for the router and a captured-request sink for
the outbound HTTP call.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from gst_ia_api.routers.webhooks import (
    _registrations,
    get_webhooks_for_event,
    router,
)
from gst_ia_api.webhook_delivery import (
    WebhookEvent,
    build_payload,
    fire_webhook,
    should_fire_high_risk_alert,
    sign_webhook,
    verify_signature,
)


# ── FastAPI test app ───────────────────────────────────────────────────────────

@pytest.fixture
def app():
    _registrations.clear()
    application = FastAPI()
    application.include_router(router)
    return application


@pytest.fixture
def client(app):
    return TestClient(app)


# ── Router: registration CRUD ─────────────────────────────────────────────────

class TestWebhookRouter:
    def test_register_webhook_returns_201(self, client):
        resp = client.post('/webhooks', json={
            'url': 'https://example.com/hook',
            'secret': 'mysecret',
            'events': ['job.completed'],
            'tenant_id': 'T1',
        })
        assert resp.status_code == 201

    def test_register_webhook_returns_webhook_id(self, client):
        resp = client.post('/webhooks', json={
            'url': 'https://example.com/hook',
            'secret': 'mysecret',
            'events': ['job.completed'],
            'tenant_id': 'T1',
        })
        data = resp.json()
        assert 'webhook_id' in data
        assert len(data['webhook_id']) == 36  # UUID format

    def test_list_webhooks_returns_registered(self, client):
        client.post('/webhooks', json={
            'url': 'https://example.com/hook1',
            'secret': 's1',
            'events': ['job.completed'],
            'tenant_id': 'T2',
        })
        resp = client.get('/webhooks?tenant_id=T2')
        assert resp.status_code == 200
        data = resp.json()
        assert len(data['webhooks']) == 1
        assert data['webhooks'][0]['url'] == 'https://example.com/hook1'

    def test_list_webhooks_tenant_isolation(self, client):
        client.post('/webhooks', json={
            'url': 'https://t1.example.com/',
            'secret': 's1',
            'events': ['job.completed'],
            'tenant_id': 'TENANT_A',
        })
        client.post('/webhooks', json={
            'url': 'https://t2.example.com/',
            'secret': 's2',
            'events': ['job.failed'],
            'tenant_id': 'TENANT_B',
        })
        resp_a = client.get('/webhooks?tenant_id=TENANT_A')
        resp_b = client.get('/webhooks?tenant_id=TENANT_B')

        assert len(resp_a.json()['webhooks']) == 1
        assert len(resp_b.json()['webhooks']) == 1

    def test_delete_webhook_returns_204(self, client):
        reg = client.post('/webhooks', json={
            'url': 'https://example.com/del',
            'secret': 's',
            'events': ['job.completed'],
            'tenant_id': 'T3',
        }).json()

        resp = client.delete(f'/webhooks/{reg["webhook_id"]}?tenant_id=T3')
        assert resp.status_code == 204

    def test_delete_webhook_tenant_isolation(self, client):
        reg = client.post('/webhooks', json={
            'url': 'https://example.com/iso',
            'secret': 's',
            'events': ['job.completed'],
            'tenant_id': 'OWNER',
        }).json()

        # Different tenant cannot delete
        resp = client.delete(f'/webhooks/{reg["webhook_id"]}?tenant_id=OTHER')
        assert resp.status_code == 404

    def test_register_all_5_event_types(self, client):
        events = ['job.completed', 'job.failed', 'high_risk_detected', 'notice.deadline', 'vendor.risk_change']
        resp = client.post('/webhooks', json={
            'url': 'https://example.com/all',
            'secret': 's',
            'events': events,
            'tenant_id': 'T4',
        })
        assert resp.status_code == 201
        data = resp.json()
        assert set(data['events']) == set(events)

    def test_get_webhooks_for_event_returns_matching(self, client):
        client.post('/webhooks', json={
            'url': 'https://example.com/ev',
            'secret': 's',
            'events': ['job.completed', 'job.failed'],
            'tenant_id': 'T5',
        })
        hooks = get_webhooks_for_event('T5', WebhookEvent.JOB_COMPLETED)
        assert len(hooks) == 1

    def test_get_webhooks_for_event_excludes_non_subscribed(self, client):
        client.post('/webhooks', json={
            'url': 'https://example.com/ev2',
            'secret': 's',
            'events': ['job.completed'],
            'tenant_id': 'T6',
        })
        hooks = get_webhooks_for_event('T6', WebhookEvent.JOB_FAILED)
        assert len(hooks) == 0


# ── Delivery: mock HTTP server ────────────────────────────────────────────────

class _CaptureHandler(BaseHTTPRequestHandler):
    """HTTP handler that captures the last received request."""
    received: dict = {}

    def do_POST(self):
        length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(length)
        _CaptureHandler.received = {
            'path': self.path,
            'body': body,
            'headers': {k.lower(): v for k, v in self.headers.items()},
        }
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass  # suppress server logs in test output


@pytest.fixture
def mock_server():
    server = HTTPServer(('127.0.0.1', 0), _CaptureHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f'http://127.0.0.1:{port}/hook'
    server.shutdown()


class TestWebhookDeliveryEndToEnd:
    def test_job_completion_fires_webhook(self, mock_server):
        """Fire a job.completed event → mock server receives the request."""
        import httpx
        secret = 'end-to-end-secret'
        data = {'job_id': 'job-e2e-001', 'status': 'complete'}

        result = fire_webhook(mock_server, secret, WebhookEvent.JOB_COMPLETED, data)

        assert result is True
        assert _CaptureHandler.received.get('body') is not None

    def test_received_body_is_valid_json(self, mock_server):
        import httpx
        fire_webhook(mock_server, 'secret', WebhookEvent.JOB_COMPLETED, {'k': 'v'})
        body = _CaptureHandler.received['body']
        parsed = json.loads(body)
        assert parsed['event'] == 'job.completed'

    def test_received_signature_is_verifiable(self, mock_server):
        import httpx
        secret = 'verify-e2e'
        fire_webhook(mock_server, secret, WebhookEvent.JOB_COMPLETED, {'k': 'v'})

        body = _CaptureHandler.received['body']
        sig_header = _CaptureHandler.received['headers'].get('x-gst-signature')
        assert sig_header is not None
        assert verify_signature(secret, body, sig_header) is True

    def test_high_risk_alert_fires_correct_event(self, mock_server):
        import httpx
        secret = 'alert-secret'
        fire_webhook(
            mock_server, secret, WebhookEvent.HIGH_RISK_DETECTED,
            {'itc_at_risk_inr': '75000'},
        )
        body = json.loads(_CaptureHandler.received['body'])
        assert body['event'] == 'high_risk_detected'

    def test_stable_event_id_is_preserved(self, mock_server):
        import httpx
        eid = 'stable-event-id-xyz'
        fire_webhook(mock_server, 'secret', WebhookEvent.JOB_COMPLETED, {}, event_id=eid)
        body = json.loads(_CaptureHandler.received['body'])
        assert body['event_id'] == eid


# ── Retry semantics (via mock, no real Celery needed) ─────────────────────────

class TestWebhookRetrySemantics:
    def test_fire_webhook_returns_false_on_5xx_for_retry_trigger(self):
        """Returning False signals the Celery task should retry."""
        client = MagicMock()
        client.post.return_value = MagicMock(status_code=503)

        result = fire_webhook('http://example.com', 'secret', WebhookEvent.JOB_COMPLETED, {}, http_client=client)
        assert result is False

    def test_fire_webhook_connection_error_propagates(self):
        """Network errors propagate so Celery retry-on-exception works."""
        client = MagicMock()
        client.post.side_effect = ConnectionError('network unreachable')

        with pytest.raises(ConnectionError):
            fire_webhook('http://example.com', 'secret', WebhookEvent.JOB_COMPLETED, {}, http_client=client)

    def test_all_retries_exhausted_scenario(self):
        """Simulate 3 failures — the caller is expected to log WEBHOOK_DELIVERY_FAILED."""
        from gst_ia_api.webhook_delivery import RETRY_DELAYS, MAX_RETRIES

        client = MagicMock()
        client.post.return_value = MagicMock(status_code=500)

        results = []
        for attempt in range(MAX_RETRIES):
            results.append(
                fire_webhook('http://example.com', 'secret', WebhookEvent.JOB_FAILED, {}, http_client=client)
            )

        # All attempts failed
        assert all(r is False for r in results)
        assert client.post.call_count == MAX_RETRIES


# ── Auto-alert integration ────────────────────────────────────────────────────

class TestAutoAlertIntegration:
    def test_should_fire_alert_for_high_itc_risk(self):
        assert should_fire_high_risk_alert(Decimal('75000')) is True

    def test_should_not_fire_alert_below_threshold(self):
        assert should_fire_high_risk_alert(Decimal('49000')) is False

    def test_alert_event_type_is_high_risk_detected(self):
        assert WebhookEvent.HIGH_RISK_DETECTED == 'high_risk_detected'
