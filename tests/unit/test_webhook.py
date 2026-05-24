"""Unit tests for webhook_delivery.py (Phase 13).

Covers:
- HMAC-SHA256 signature is verifiable by receiver
- fire_webhook returns False on 4xx/5xx
- All 5 event types represented
- build_payload uses canonical JSON (sort_keys, compact separators)
- Auto-alert threshold logic
- sign_webhook / verify_signature round-trip
"""
from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock

import pytest

from gst_ia_api.webhook_delivery import (
    DEFAULT_ALERT_THRESHOLD_INR,
    MAX_RETRIES,
    RETRY_DELAYS,
    WebhookEvent,
    build_payload,
    fire_webhook,
    should_fire_high_risk_alert,
    sign_webhook,
    verify_signature,
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _fake_response(status_code: int) -> MagicMock:
    r = MagicMock()
    r.status_code = status_code
    return r


def _fake_client(status_code: int) -> MagicMock:
    client = MagicMock()
    client.post.return_value = _fake_response(status_code)
    return client


# ── sign_webhook ──────────────────────────────────────────────────────────────

class TestSignWebhook:
    def test_returns_sha256_prefix(self):
        sig = sign_webhook('mysecret', b'hello')
        assert sig.startswith('sha256=')

    def test_signature_is_valid_hmac_sha256(self):
        secret = 'supersecret'
        body = b'{"event":"job.completed"}'
        sig = sign_webhook(secret, body)
        expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        assert sig == f'sha256={expected}'

    def test_different_secrets_produce_different_sigs(self):
        body = b'same body'
        sig1 = sign_webhook('secret-a', body)
        sig2 = sign_webhook('secret-b', body)
        assert sig1 != sig2

    def test_different_bodies_produce_different_sigs(self):
        secret = 'same-secret'
        sig1 = sign_webhook(secret, b'body one')
        sig2 = sign_webhook(secret, b'body two')
        assert sig1 != sig2

    def test_verify_signature_round_trip(self):
        secret = 'round-trip-secret'
        body = b'{"some": "payload"}'
        sig = sign_webhook(secret, body)
        assert verify_signature(secret, body, sig) is True

    def test_verify_signature_rejects_tampered_body(self):
        secret = 'tamper-test'
        body = b'original body'
        sig = sign_webhook(secret, body)
        assert verify_signature(secret, b'tampered body', sig) is False

    def test_verify_signature_rejects_wrong_secret(self):
        body = b'some body'
        sig = sign_webhook('correct-secret', body)
        assert verify_signature('wrong-secret', body, sig) is False


# ── build_payload ─────────────────────────────────────────────────────────────

class TestBuildPayload:
    def test_payload_is_valid_json(self):
        body = build_payload(WebhookEvent.JOB_COMPLETED, {'job_id': 'j1'})
        parsed = json.loads(body)
        assert isinstance(parsed, dict)

    def test_payload_contains_event_field(self):
        body = build_payload(WebhookEvent.JOB_FAILED, {'job_id': 'j2'})
        parsed = json.loads(body)
        assert parsed['event'] == 'job.failed'

    def test_payload_contains_event_id(self):
        body = build_payload(WebhookEvent.HIGH_RISK_DETECTED, {})
        parsed = json.loads(body)
        assert 'event_id' in parsed
        # Should be a valid UUID
        uuid.UUID(parsed['event_id'])

    def test_stable_event_id_when_provided(self):
        eid = 'fixed-event-id-123'
        body = build_payload(WebhookEvent.JOB_COMPLETED, {}, event_id=eid)
        parsed = json.loads(body)
        assert parsed['event_id'] == eid

    def test_payload_uses_sort_keys(self):
        data = {'z_key': 1, 'a_key': 2}
        body = build_payload(WebhookEvent.JOB_COMPLETED, data)
        text = body.decode()
        # Keys must be sorted → 'a_key' before 'z_key' in the JSON
        assert text.index('"a_key"') < text.index('"z_key"')

    def test_payload_uses_compact_separators(self):
        body = build_payload(WebhookEvent.JOB_COMPLETED, {'k': 'v'})
        text = body.decode()
        # No spaces after ':' or ','
        assert ': ' not in text
        assert ', ' not in text

    def test_payload_includes_data(self):
        data = {'job_id': 'abc', 'status': 'complete'}
        body = build_payload(WebhookEvent.JOB_COMPLETED, data)
        parsed = json.loads(body)
        assert parsed['data'] == data


# ── fire_webhook ──────────────────────────────────────────────────────────────

class TestFireWebhook:
    def test_returns_true_on_200(self):
        client = _fake_client(200)
        result = fire_webhook('http://example.com/hook', 'secret', WebhookEvent.JOB_COMPLETED, {}, http_client=client)
        assert result is True

    def test_returns_true_on_201(self):
        client = _fake_client(201)
        result = fire_webhook('http://example.com/hook', 'secret', WebhookEvent.JOB_COMPLETED, {}, http_client=client)
        assert result is True

    def test_returns_false_on_400(self):
        client = _fake_client(400)
        result = fire_webhook('http://example.com/hook', 'secret', WebhookEvent.JOB_COMPLETED, {}, http_client=client)
        assert result is False

    def test_returns_false_on_404(self):
        client = _fake_client(404)
        result = fire_webhook('http://example.com/hook', 'secret', WebhookEvent.JOB_FAILED, {}, http_client=client)
        assert result is False

    def test_returns_false_on_500(self):
        client = _fake_client(500)
        result = fire_webhook('http://example.com/hook', 'secret', WebhookEvent.HIGH_RISK_DETECTED, {}, http_client=client)
        assert result is False

    def test_returns_false_on_503(self):
        client = _fake_client(503)
        result = fire_webhook('http://example.com/hook', 'secret', WebhookEvent.NOTICE_DEADLINE, {}, http_client=client)
        assert result is False

    def test_signature_header_sent(self):
        client = _fake_client(200)
        fire_webhook('http://example.com/hook', 'my-secret', WebhookEvent.JOB_COMPLETED, {'k': 'v'}, http_client=client)

        call_kwargs = client.post.call_args
        headers = call_kwargs.kwargs.get('headers') or call_kwargs[1].get('headers')
        assert 'X-GST-Signature' in headers
        assert headers['X-GST-Signature'].startswith('sha256=')

    def test_signature_is_verifiable(self):
        secret = 'verify-me'
        captured: dict = {}

        def fake_post(url, *, content, headers, timeout):
            captured['body'] = content
            captured['sig'] = headers['X-GST-Signature']
            return _fake_response(200)

        client = MagicMock()
        client.post.side_effect = fake_post

        fire_webhook('http://example.com', secret, WebhookEvent.JOB_COMPLETED, {'x': 1}, http_client=client)

        assert verify_signature(secret, captured['body'], captured['sig']) is True

    def test_event_type_header_sent(self):
        client = _fake_client(200)
        fire_webhook('http://example.com/hook', 'secret', WebhookEvent.VENDOR_RISK_CHANGE, {}, http_client=client)

        call_kwargs = client.post.call_args
        headers = call_kwargs.kwargs.get('headers') or call_kwargs[1].get('headers')
        assert headers['X-GST-Event'] == 'vendor.risk_change'

    def test_content_type_is_json(self):
        client = _fake_client(200)
        fire_webhook('http://example.com/hook', 'secret', WebhookEvent.JOB_COMPLETED, {}, http_client=client)

        call_kwargs = client.post.call_args
        headers = call_kwargs.kwargs.get('headers') or call_kwargs[1].get('headers')
        assert headers['Content-Type'] == 'application/json'

    def test_all_5_event_types_deliverable(self):
        for event in WebhookEvent:
            client = _fake_client(200)
            result = fire_webhook('http://example.com', 'secret', event, {}, http_client=client)
            assert result is True, f'fire_webhook failed for event {event}'


# ── Retry schedule ────────────────────────────────────────────────────────────

class TestRetrySchedule:
    def test_max_retries_is_3(self):
        assert MAX_RETRIES == 3

    def test_retry_delays_are_30_120_300(self):
        assert list(RETRY_DELAYS) == [30, 120, 300]

    def test_retry_delays_are_strictly_increasing(self):
        for i in range(len(RETRY_DELAYS) - 1):
            assert RETRY_DELAYS[i] < RETRY_DELAYS[i + 1]


# ── Auto-alert threshold ──────────────────────────────────────────────────────

class TestAutoAlertThreshold:
    def test_default_threshold_is_50000(self):
        assert DEFAULT_ALERT_THRESHOLD_INR == Decimal('50000')

    def test_fires_when_at_risk_exceeds_threshold(self):
        assert should_fire_high_risk_alert(Decimal('50001')) is True

    def test_does_not_fire_when_at_risk_equals_threshold(self):
        assert should_fire_high_risk_alert(Decimal('50000')) is False

    def test_does_not_fire_when_at_risk_below_threshold(self):
        assert should_fire_high_risk_alert(Decimal('49999')) is False

    def test_custom_threshold_respected(self):
        assert should_fire_high_risk_alert(Decimal('10001'), Decimal('10000')) is True
        assert should_fire_high_risk_alert(Decimal('9999'), Decimal('10000')) is False

    def test_fires_for_very_large_at_risk(self):
        assert should_fire_high_risk_alert(Decimal('9999999')) is True


# ── WebhookEvent enum ─────────────────────────────────────────────────────────

class TestWebhookEventEnum:
    def test_all_5_event_types_exist(self):
        names = {e.value for e in WebhookEvent}
        assert 'job.completed' in names
        assert 'job.failed' in names
        assert 'high_risk_detected' in names
        assert 'notice.deadline' in names
        assert 'vendor.risk_change' in names

    def test_exactly_5_event_types(self):
        assert len(list(WebhookEvent)) == 5
