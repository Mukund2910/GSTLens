"""Regression tests for the `_update_job` → webhook-firing path.

These guard:
  - Job transitions to 'complete' fire JOB_COMPLETED webhooks.
  - Job transitions to 'failed'  fire JOB_FAILED   webhooks.
  - `get_webhooks_for_event` is consulted with the correct event.
  - Each registered webhook is delivered with the PRD-mandated retry chain
    (mocked at the HTTP transport layer so the test doesn't sleep for ≥ 7.5 minutes).

The previous bug was that `_update_job` updated job state but never fired any
webhook on completion / failure, so every JOB_COMPLETED registration was
silently a no-op. The test mocks only `httpx.post` (the external transport),
calling real `_update_job`, real `_fire_job_status_webhooks`, real
`deliver_webhook_with_retry`, and real `fire_webhook`.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from unittest.mock import MagicMock

import pytest

from gst_ia_api.routers.jobs import _update_job
from gst_ia_api.routers.webhooks import _registrations
from gst_ia_api.webhook_delivery import WebhookEvent


def _seed_job(status: str = 'queued', tenant_id: uuid.UUID | None = None) -> tuple[str, str]:
    """Insert a row into the (SQLite test) `analysis_jobs` table.

    Returns (job_id_str, tenant_id_str).
    """
    from gst_ia_api.db.session import get_sync_session
    from gst_ia_api.db.models import AnalysisJob

    job_id    = uuid.uuid4()
    tenant_id = tenant_id or uuid.uuid4()
    client_id = uuid.uuid4()
    with get_sync_session() as session:
        session.add(AnalysisJob(
            id=job_id,
            tenant_id=tenant_id,
            client_id=client_id,
            task_type='GSTR2B_RECONCILE',
            status=status,
        ))
        session.commit()
    return str(job_id), str(tenant_id)


def _register_webhook(tenant_id: str, events: list[str]) -> dict:
    """Register an in-memory webhook for the tenant; return the record."""
    webhook_id = str(uuid.uuid4())
    rec = {
        'webhook_id':          webhook_id,
        'tenant_id':           tenant_id,
        'url':                 'http://example.invalid/hook',
        'secret':              'unit-test-secret',
        'events':              events,
        'alert_threshold_inr': 50_000.0,
        'is_active':           True,
    }
    _registrations[webhook_id] = rec
    return rec


class _FakeHttpClient:
    """Minimal stand-in for `httpx` exposing only `.post(...)`.

    Records every post and returns a 2xx (configurable). Used to verify the
    full firing pipeline talks to the HTTP layer with the right payload.
    """

    def __init__(self, status_code: int = 200) -> None:
        self._status = status_code
        self.calls: list[dict] = []

    def post(self, url, content=None, headers=None, timeout=None):
        self.calls.append({
            'url':     url,
            'content': content,
            'headers': dict(headers or {}),
            'timeout': timeout,
        })
        return MagicMock(status_code=self._status)


@pytest.fixture
def http_client(monkeypatch):
    """Replace the HTTP transport used by fire_webhook with a recording fake.

    Mocks at the layer immediately below fire_webhook — fire_webhook itself,
    deliver_webhook_with_retry, _fire_job_status_webhooks, and _update_job
    all run their real implementations.
    """
    fake = _FakeHttpClient()
    import gst_ia_api.webhook_delivery as wd

    real_fire = wd.fire_webhook

    def fire_with_fake_client(*args, **kwargs):
        # `_fire_job_status_webhooks` calls `fire_webhook` without an http_client
        # kwarg, but `deliver_webhook_with_retry` forwards `http_client=None`.
        # Replace any None value with the fake.
        if kwargs.get('http_client') is None:
            kwargs['http_client'] = fake
        return real_fire(*args, **kwargs)

    monkeypatch.setattr(wd, 'fire_webhook', fire_with_fake_client)
    return fake


@pytest.fixture
def fast_retry(monkeypatch):
    """Skip the 30/120/300s sleep between retries so tests run in ms."""
    import gst_ia_api.webhook_delivery as wd
    real_deliver = wd.deliver_webhook_with_retry

    def no_sleep_deliver(*args, **kwargs):
        kwargs.setdefault('sleep_fn', lambda _s: None)
        return real_deliver(*args, **kwargs)

    monkeypatch.setattr(wd, 'deliver_webhook_with_retry', no_sleep_deliver)
    # Also re-bind the symbol that jobs.py imported when its module was loaded.
    import gst_ia_api.routers.jobs as jobs_mod
    monkeypatch.setattr(jobs_mod, '_fire_job_status_webhooks_orig',
                        getattr(jobs_mod, '_fire_job_status_webhooks', None),
                        raising=False)
    return no_sleep_deliver


def _wait_for_calls(fake_client: _FakeHttpClient, count: int, timeout: float = 5.0) -> None:
    """Block until the fake client has received `count` calls (background thread)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if len(fake_client.calls) >= count:
            return
        time.sleep(0.02)


# ─── Tests ────────────────────────────────────────────────────────────────────

class TestJobCompleteFiresWebhook:
    def test_complete_fires_job_completed(self, http_client, fast_retry):
        job_id, tenant_id = _seed_job()
        _register_webhook(tenant_id, ['job.completed'])

        _update_job(job_id, status='complete', result={'foo': 'bar'})
        _wait_for_calls(http_client, 1)

        assert len(http_client.calls) == 1, (
            f'Expected 1 POST to the registered webhook, got {len(http_client.calls)}. '
            f'_update_job is not firing JOB_COMPLETED.'
        )
        sent = http_client.calls[0]
        # Header carries the event type
        assert sent['headers'].get('X-GST-Event') == str(WebhookEvent.JOB_COMPLETED)
        # Body carries job_id and status
        body = json.loads(sent['content'])
        assert body['event'] == 'job.completed'
        assert body['data']['job_id'] == job_id
        assert body['data']['status'] == 'complete'

    def test_failed_fires_job_failed(self, http_client, fast_retry):
        job_id, tenant_id = _seed_job()
        _register_webhook(tenant_id, ['job.failed'])

        _update_job(
            job_id, status='failed',
            error_code='INTERNAL_ERROR', error_message='boom',
        )
        _wait_for_calls(http_client, 1)

        assert len(http_client.calls) == 1
        body = json.loads(http_client.calls[0]['content'])
        assert body['event'] == 'job.failed'
        assert body['data']['error_code'] == 'INTERNAL_ERROR'

    def test_no_webhook_registered_no_post(self, http_client, fast_retry):
        job_id, _ = _seed_job()
        _update_job(job_id, status='complete', result={})
        _wait_for_calls(http_client, 1, timeout=0.5)
        assert http_client.calls == []

    def test_event_filter_only_matching_events_fired(self, http_client, fast_retry):
        """A webhook subscribed only to job.failed must NOT receive a job.completed."""
        job_id, tenant_id = _seed_job()
        _register_webhook(tenant_id, ['job.failed'])
        _update_job(job_id, status='complete', result={})
        _wait_for_calls(http_client, 1, timeout=0.5)
        assert http_client.calls == []

    def test_multiple_subscribers_each_get_their_own_delivery(self, http_client, fast_retry):
        job_id, tenant_id = _seed_job()
        _register_webhook(tenant_id, ['job.completed'])
        _register_webhook(tenant_id, ['job.completed'])
        _update_job(job_id, status='complete', result={})
        _wait_for_calls(http_client, 2)
        assert len(http_client.calls) == 2

    def test_tenant_isolation_no_cross_delivery(self, http_client, fast_retry):
        """A webhook on tenant B must not be fired by tenant A's job completion."""
        job_id_a, tenant_a = _seed_job()
        _register_webhook(str(uuid.uuid4()), ['job.completed'])   # belongs to a different tenant
        _update_job(job_id_a, status='complete', result={})
        _wait_for_calls(http_client, 1, timeout=0.5)
        assert http_client.calls == []


class TestRetryChainPreserved:
    def test_transient_5xx_then_2xx_retries_until_success(self, monkeypatch):
        """A transient 503 followed by a 200 must succeed via the retry chain
        — this guards the PRD-mandated 30/120/300s retry schedule."""

        from gst_ia_api.webhook_delivery import (
            WebhookEvent as Event,
            deliver_webhook_with_retry,
        )

        statuses = iter([503, 503, 200])
        calls = []

        class _Client:
            def post(self, url, content=None, headers=None, timeout=None):
                calls.append(1)
                return MagicMock(status_code=next(statuses))

        result = deliver_webhook_with_retry(
            'http://example.invalid/hook',
            'secret',
            Event.JOB_COMPLETED,
            {'job_id': 'x'},
            http_client=_Client(),
            sleep_fn=lambda _: None,
        )
        assert result is True
        assert len(calls) == 3, (
            f'Retry chain not honored — expected 3 attempts, got {len(calls)}. '
            f'PRD specifies 30/120/300s retries.'
        )

    def test_all_attempts_fail_returns_false(self):
        from gst_ia_api.webhook_delivery import (
            WebhookEvent as Event,
            RETRY_DELAYS,
            deliver_webhook_with_retry,
        )
        calls = []

        class _Client:
            def post(self, url, content=None, headers=None, timeout=None):
                calls.append(1)
                return MagicMock(status_code=500)

        ok = deliver_webhook_with_retry(
            'http://example.invalid/hook', 'secret',
            Event.JOB_COMPLETED, {},
            http_client=_Client(), sleep_fn=lambda _: None,
        )
        assert ok is False
        # 1 initial + len(RETRY_DELAYS) retries == PRD-mandated total attempts
        assert len(calls) == len(RETRY_DELAYS) + 1

    def test_connection_error_is_caught_and_retried(self):
        from gst_ia_api.webhook_delivery import (
            WebhookEvent as Event,
            deliver_webhook_with_retry,
        )
        attempts = [0]

        class _Client:
            def post(self, *a, **kw):
                attempts[0] += 1
                if attempts[0] < 3:
                    raise ConnectionError('socket')
                return MagicMock(status_code=200)

        ok = deliver_webhook_with_retry(
            'http://example.invalid/hook', 'secret',
            Event.JOB_COMPLETED, {},
            http_client=_Client(), sleep_fn=lambda _: None,
        )
        assert ok is True
        assert attempts[0] == 3

    def test_retry_delays_match_prd_30_120_300_via_dispatcher(self):
        """The PRD 30/120/300 schedule must survive when invoked through the
        async dispatcher path (which is what production actually uses)."""
        from gst_ia_api.webhook_delivery import (
            RETRY_DELAYS,
            WebhookEvent as Event,
            dispatch_webhook_async,
        )

        assert RETRY_DELAYS == (30, 120, 300)

        sleeps: list[int] = []

        class _Client:
            def post(self, *a, **kw):
                return MagicMock(status_code=500)

        # Audit no-op; we only want the delay sequence here.
        def _noop_audit(**kw):
            return None

        t = dispatch_webhook_async(
            webhook_id='wh-test-1',
            url='http://example.invalid/hook',
            secret='secret',
            event=Event.JOB_COMPLETED,
            data={},
            tenant_id=str(uuid.uuid4()),
            job_id=str(uuid.uuid4()),
            audit_log_event=_noop_audit,
            http_client=_Client(),
            sleep_fn=lambda s: sleeps.append(s),
        )
        t.join(timeout=2.0)
        assert sleeps == [30, 120, 300]

    def test_retry_delays_match_prd_30_120_300(self):
        """PRD mandates 3 retries at 30s / 120s / 300s.

        Asserting the count alone lets a future change set RETRY_DELAYS to
        [1, 1, 1] for faster tests and pass without anyone noticing the
        production retry budget collapsed from 7.5 minutes to 3 seconds.
        This test reads `RETRY_DELAYS` directly and verifies the actual
        wait-times sleep_fn is called with.
        """
        from gst_ia_api.webhook_delivery import (
            RETRY_DELAYS,
            WebhookEvent as Event,
            deliver_webhook_with_retry,
        )
        # PRD constant lock — if anyone weakens the schedule, this fires.
        assert RETRY_DELAYS == (30, 120, 300), (
            f'RETRY_DELAYS must remain (30, 120, 300) per PRD, got {RETRY_DELAYS}'
        )

        sleeps: list[int] = []

        class _Client:
            def post(self, *a, **kw):
                return MagicMock(status_code=500)

        ok = deliver_webhook_with_retry(
            'http://example.invalid/hook', 'secret',
            Event.JOB_COMPLETED, {},
            http_client=_Client(),
            sleep_fn=lambda s: sleeps.append(s),
        )
        assert ok is False
        # Exactly the three PRD-mandated delays, in order, between the four attempts.
        assert sleeps == [30, 120, 300], (
            f'Expected sleeps of [30, 120, 300] between retry attempts, '
            f'got {sleeps}. The PRD-mandated retry budget has been weakened.'
        )


# ── Audit rows around webhook dispatch ────────────────────────────────────────

class _AuditCollector:
    """Spy that replaces audit_logger.log_event so we can assert what the
    dispatcher recorded without touching the in-memory store."""

    def __init__(self) -> None:
        self.events: list[dict] = []

    def __call__(self, *, tenant_id, actor_id, event_type, event_data,
                 client_id=None, entity_type=None, entity_id=None,
                 ip_address=None) -> None:
        self.events.append({
            'tenant_id':  tenant_id,
            'actor_id':   actor_id,
            'event_type': event_type,
            'event_data': dict(event_data),
        })


class TestAuditTrailOnDispatch:
    """A 200 / all-500 / transient-error dispatch must each leave exactly two
    audit rows: one `webhook.attempt_started` and one terminal event. The
    reaper described in docs/production_checklist.md depends on this
    invariant — three rows for one dispatch breaks its query."""

    def _dispatch(self, audit, client, sleep_fn=lambda _s: None):
        from gst_ia_api.webhook_delivery import (
            WebhookEvent as Event,
            dispatch_webhook_async,
        )
        return dispatch_webhook_async(
            webhook_id='wh-audit-test',
            url='http://example.invalid/hook',
            secret='secret',
            event=Event.JOB_COMPLETED,
            data={'job_id': 'jx'},
            tenant_id=str(uuid.uuid4()),
            job_id=str(uuid.uuid4()),
            audit_log_event=audit,
            http_client=client,
            sleep_fn=sleep_fn,
        )

    def test_successful_dispatch_writes_attempt_started_then_delivered(self):
        audit = _AuditCollector()

        class _Ok:
            def post(self, *a, **kw):
                return MagicMock(status_code=200)

        t = self._dispatch(audit, _Ok())
        t.join(timeout=2.0)

        types = [e['event_type'] for e in audit.events]
        assert types == ['webhook.attempt_started', 'webhook.delivered'], types
        # Both rows must reference the same webhook_id so a reaper can pair them.
        for e in audit.events:
            assert e['event_data']['webhook_id'] == 'wh-audit-test'

    def test_all_failures_dispatch_writes_attempt_started_then_failed(self):
        audit = _AuditCollector()

        class _AlwaysFail:
            def post(self, *a, **kw):
                return MagicMock(status_code=500)

        t = self._dispatch(audit, _AlwaysFail())
        t.join(timeout=2.0)

        types = [e['event_type'] for e in audit.events]
        assert types == ['webhook.attempt_started', 'webhook.failed'], types

    def test_transient_error_then_success_writes_exactly_two_rows(self):
        """Three retries that finally land a 200 must NOT produce three audit
        rows — only one start and one terminal outcome, regardless of internal
        retries."""
        audit = _AuditCollector()
        statuses = iter([503, 503, 200])

        class _Flaky:
            def post(self, *a, **kw):
                return MagicMock(status_code=next(statuses))

        t = self._dispatch(audit, _Flaky())
        t.join(timeout=2.0)

        types = [e['event_type'] for e in audit.events]
        assert len(audit.events) == 2, (
            f'Expected exactly 2 audit rows (start + terminal), got '
            f'{len(audit.events)} ({types}). Internal retries must not produce '
            f'extra audit rows or the reaper query breaks.'
        )
        assert types == ['webhook.attempt_started', 'webhook.delivered']

    def test_uncaught_exception_from_deliver_writes_failed_with_error(
        self, monkeypatch,
    ):
        """A bug or runtime catastrophe inside `deliver_webhook_with_retry`
        that escapes its own try/except must still produce a
        `webhook.failed` audit row with the exception string captured —
        this is the dispatcher's safety net for the reaper."""
        import gst_ia_api.webhook_delivery as wd

        def _exploding_deliver(*args, **kwargs):
            raise RuntimeError('deliver loop blew up')

        monkeypatch.setattr(wd, 'deliver_webhook_with_retry', _exploding_deliver)

        audit = _AuditCollector()

        # _dispatch ignores http_client in this case because deliver is patched.
        t = self._dispatch(audit, MagicMock())
        t.join(timeout=2.0)

        types = [e['event_type'] for e in audit.events]
        assert types == ['webhook.attempt_started', 'webhook.failed'], types
        last = audit.events[-1]['event_data']
        assert 'error' in last
        assert 'deliver loop blew up' in last['error']

    def test_all_post_failures_writes_failed_without_error_field(self):
        """When every HTTP attempt returns 5xx but no exception escapes the
        retry loop, the audit row still records `webhook.failed` — no error
        string because `deliver_webhook_with_retry` handled it internally."""
        audit = _AuditCollector()

        class _AlwaysFail:
            def post(self, *a, **kw):
                return MagicMock(status_code=500)

        t = self._dispatch(audit, _AlwaysFail())
        t.join(timeout=2.0)

        types = [e['event_type'] for e in audit.events]
        assert types == ['webhook.attempt_started', 'webhook.failed'], types
        # No error field is required here — the retry chain handled all 5xx
        # internally; the failure is captured by the terminal event_type.
        last = audit.events[-1]['event_data']
        assert 'error' not in last


# ── Graceful shutdown — daemon threads are joined ─────────────────────────────

class TestShutdownJoinsInflightWebhooks:
    def test_join_returns_immediately_when_no_threads(self):
        from gst_ia_api.webhook_delivery import join_inflight_webhook_threads
        # No dispatches → nothing to wait for. Must not block.
        stragglers = join_inflight_webhook_threads(timeout=1.0)
        assert stragglers == []

    def test_join_completes_within_grace_when_thread_finishes_quickly(self):
        """A delivery that finishes inside the grace period must be joined
        cleanly (returns no stragglers)."""
        from gst_ia_api.webhook_delivery import (
            WebhookEvent as Event,
            dispatch_webhook_async,
            join_inflight_webhook_threads,
        )

        class _Ok:
            def post(self, *a, **kw):
                return MagicMock(status_code=200)

        audit = _AuditCollector()
        dispatch_webhook_async(
            webhook_id='wh-shutdown-fast',
            url='http://example.invalid/hook',
            secret='secret',
            event=Event.JOB_COMPLETED,
            data={},
            tenant_id=str(uuid.uuid4()),
            audit_log_event=audit,
            http_client=_Ok(),
            sleep_fn=lambda _: None,
        )
        stragglers = join_inflight_webhook_threads(timeout=5.0)
        assert stragglers == []

    def test_join_reports_stragglers_when_thread_exceeds_grace(self):
        """A delivery that is still sleeping when grace expires must be
        reported by name so the on-call has a starting point for the reaper.
        The thread name carries the webhook_id prefix and event_type."""
        from gst_ia_api.webhook_delivery import (
            WebhookEvent as Event,
            dispatch_webhook_async,
            join_inflight_webhook_threads,
        )

        # Block the delivery thread inside sleep_fn so it can't finish
        # within the grace budget. We release it after the assertion.
        release = threading.Event()

        def _block(_secs):
            release.wait(timeout=5.0)

        class _AlwaysFail:
            def post(self, *a, **kw):
                return MagicMock(status_code=500)

        audit = _AuditCollector()
        dispatch_webhook_async(
            webhook_id='wh-shutdown-slow',
            url='http://example.invalid/hook',
            secret='secret',
            event=Event.JOB_COMPLETED,
            data={},
            tenant_id=str(uuid.uuid4()),
            audit_log_event=audit,
            http_client=_AlwaysFail(),
            sleep_fn=_block,
        )

        # Tight grace so we don't sit here forever — 200 ms is plenty for the
        # join attempt to complete and return the thread as alive.
        stragglers = join_inflight_webhook_threads(timeout=0.2)
        try:
            assert len(stragglers) == 1, stragglers
            assert 'wh-shutd' in stragglers[0]
            assert 'job.completed' in stragglers[0]
        finally:
            release.set()
