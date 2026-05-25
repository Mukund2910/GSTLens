"""Integration tests for Phase 19 — Tenant Data Isolation (6 scenarios).

All 6 scenarios from PRD Section 24.3 must return 403 (not 404, not 200):

  1. Tenant A's job ID unreachable by Tenant B → 403
  2. Tenant A's S3 file path is tenant-scoped (key includes tenant_id, no cross-access)
  3. Direct DB query with Tenant B context returns 0 rows for Tenant A jobs
     (tested via build_rls_sql — verifies SET LOCAL uses correct tenant_id)
  4. Redis raw row key for Tenant A inaccessible in Tenant B context
     (tested via key namespace format)
  5. Webhook only fires to the tenant that owns the job
  6. Audit export only returns events for the requesting tenant

Additional tests:
  - No JWT → 403 on protected endpoints
  - Expired/tampered JWT → 403
  - Health check accessible without JWT
  - Rate limiter returns correct plan limits per tenant
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from gst_ia_api.auth import create_access_token
from gst_ia_api.main import app

_SECRET = 'dev_secret_change_in_production'

_TENANT_A = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
_TENANT_B = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'

_TOKEN_A  = create_access_token(_TENANT_A, plan='professional', secret_key=_SECRET)
_TOKEN_B  = create_access_token(_TENANT_B, plan='starter',      secret_key=_SECRET)

_HEADERS_A = {'Authorization': f'Bearer {_TOKEN_A}'}
_HEADERS_B = {'Authorization': f'Bearer {_TOKEN_B}'}

client = TestClient(app, raise_server_exceptions=False)


def _post_job(headers: dict, task: str = 'GSTR2B_RECONCILE') -> str:
    resp = client.post('/jobs', json={
        'tenant_id': 'ignored_comes_from_jwt',
        'client_id': 'c1c1c1c1-c1c1-c1c1-c1c1-c1c1c1c1c1c1',
        'task_type': task,
    }, headers=headers)
    assert resp.status_code == 202, resp.text
    return resp.json()['job_id']


# ── Scenario 1: Tenant A's job unreachable by Tenant B → 403 ──────────────────

def test_scenario_1_cross_tenant_job_access_returns_403():
    """PRD 24.3 Scenario 1: Tenant B cannot read Tenant A's job."""
    job_id = _post_job(_HEADERS_A)
    resp   = client.get(f'/jobs/{job_id}', headers=_HEADERS_B)
    assert resp.status_code == 403, f'Expected 403, got {resp.status_code}: {resp.text}'


def test_scenario_1_same_tenant_can_access_own_job():
    """Positive case: Tenant A can read its own job."""
    job_id = _post_job(_HEADERS_A)
    resp   = client.get(f'/jobs/{job_id}', headers=_HEADERS_A)
    assert resp.status_code == 200


# ── Scenario 2: S3 path is tenant-scoped ──────────────────────────────────────

def test_scenario_2_s3_key_scoped_to_tenant():
    """PRD 24.3 Scenario 2: S3 key format embeds tenant_id — cross-access impossible."""
    from gst_ia_api.storage import build_s3_key
    key_a = build_s3_key(tenant_id=_TENANT_A, client_id='C1', job_id='J1', filename='f.xlsx')
    key_b = build_s3_key(tenant_id=_TENANT_B, client_id='C1', job_id='J1', filename='f.xlsx')
    assert _TENANT_A in key_a
    assert _TENANT_B in key_b
    assert key_a != key_b  # Different tenants → different paths


def test_scenario_2_s3_key_does_not_contain_other_tenant():
    """Tenant A's key cannot accidentally match Tenant B's path."""
    from gst_ia_api.storage import build_s3_key
    key_a = build_s3_key(tenant_id=_TENANT_A, client_id='C1', job_id='J1', filename='f.xlsx')
    assert _TENANT_B not in key_a


# ── Scenario 3: RLS SET LOCAL uses correct tenant_id ─────────────────────────

def test_scenario_3_rls_sql_sets_correct_tenant():
    """PRD 24.3 Scenario 3: build_rls_sql generates correct SET LOCAL statement."""
    from gst_ia_api.db.session import build_rls_sql
    sql = build_rls_sql(_TENANT_A)
    assert 'SET LOCAL' in sql
    assert _TENANT_A in sql
    assert 'app.tenant_id' in sql


def test_scenario_3_rls_sql_different_tenants_differ():
    """Tenant A and Tenant B produce different RLS SQL statements."""
    from gst_ia_api.db.session import build_rls_sql
    sql_a = build_rls_sql(_TENANT_A)
    sql_b = build_rls_sql(_TENANT_B)
    assert sql_a != sql_b
    assert _TENANT_B not in sql_a


# ── Scenario 4: Redis key namespacing ─────────────────────────────────────────

def test_scenario_4_redis_rate_limit_key_scoped_to_tenant():
    """PRD 24.3 Scenario 4: Redis ratelimit key includes tenant_id."""
    from gst_ia_api.rate_limiter import _window_key
    key_a = _window_key(_TENANT_A, 1000)
    key_b = _window_key(_TENANT_B, 1000)
    assert _TENANT_A in key_a
    assert _TENANT_B not in key_a
    assert key_a != key_b


def test_scenario_4_redis_key_format_is_ratelimit_prefix():
    """Confirm the key starts with 'ratelimit:' as per PRD Section 16.3."""
    from gst_ia_api.rate_limiter import _window_key
    key = _window_key(_TENANT_A, 1000)
    assert key.startswith('ratelimit:')


# ── Scenario 5: Webhook scoped to owning tenant ───────────────────────────────

def test_scenario_5_webhook_list_returns_only_own_tenant():
    """PRD 24.3 Scenario 5: Tenant B cannot see Tenant A's registered webhooks."""
    from gst_ia_api.routers.webhooks import _registrations

    # Clear and seed
    _registrations.clear()
    _registrations['wh_a'] = {
        'webhook_id': 'wh_a',
        'url': 'https://example.com/a',
        'events': ['job.completed'],
        'tenant_id': _TENANT_A,
        'alert_threshold_inr': 50000.0,
    }
    _registrations['wh_b'] = {
        'webhook_id': 'wh_b',
        'url': 'https://example.com/b',
        'events': ['job.completed'],
        'tenant_id': _TENANT_B,
        'alert_threshold_inr': 50000.0,
    }

    resp_a = client.get(f'/webhooks?tenant_id={_TENANT_A}', headers=_HEADERS_A)
    assert resp_a.status_code == 200
    webhooks_a = resp_a.json()['webhooks']
    ids_a = {w['webhook_id'] for w in webhooks_a}
    assert 'wh_a' in ids_a
    assert 'wh_b' not in ids_a   # Tenant B's webhook not visible


def test_scenario_5_webhook_get_webhooks_for_event_isolates_tenant():
    """get_webhooks_for_event only returns webhooks for the specified tenant."""
    from gst_ia_api.routers.webhooks import _registrations, get_webhooks_for_event
    from gst_ia_api.webhook_delivery import WebhookEvent

    _registrations.clear()
    _registrations['wh_a'] = {
        'webhook_id': 'wh_a', 'url': 'https://a.com',
        'events': ['job.completed'], 'tenant_id': _TENANT_A,
        'alert_threshold_inr': 50000.0,
    }
    result = get_webhooks_for_event(_TENANT_B, WebhookEvent.JOB_COMPLETED)
    assert result == []  # Tenant A's webhook not delivered to Tenant B


# ── Scenario 6: Audit export scoped to requesting tenant ──────────────────────

def test_scenario_6_audit_export_scoped_to_tenant():
    """PRD 24.3 Scenario 6: Audit export only returns events for requesting tenant."""
    import gst_ia_api.audit_logger as audit_module
    from gst_ia_api.audit_logger import AuditLogger, EVENT_JOB_COMPLETED

    import uuid as _uuid
    store  = []
    logger = AuditLogger(store=store)
    logger.log_event(
        tenant_id=_TENANT_A,
        actor_id='aaaaaaaa-0000-0000-0000-000000000001',
        event_type=EVENT_JOB_COMPLETED,
        event_data={},
    )
    logger.log_event(
        tenant_id=_TENANT_B,
        actor_id='bbbbbbbb-0000-0000-0000-000000000001',
        event_type=EVENT_JOB_COMPLETED,
        event_data={},
    )

    results_a = logger.get_events(tenant_id=_TENANT_A)
    results_b = logger.get_events(tenant_id=_TENANT_B)

    assert all(e['tenant_id'] == _uuid.UUID(_TENANT_A) for e in results_a)
    assert all(e['tenant_id'] == _uuid.UUID(_TENANT_B) for e in results_b)
    assert len(results_a) == 1
    assert len(results_b) == 1


# ── JWT enforcement tests ──────────────────────────────────────────────────────

def test_no_jwt_returns_403_on_protected_endpoint():
    """Missing Authorization header → 403 on non-health endpoint."""
    resp = client.post('/jobs', json={
        'tenant_id': 'T1', 'client_id': 'C1', 'task_type': 'GSTR2B_RECONCILE'
    })
    assert resp.status_code == 403


def test_tampered_jwt_returns_403():
    """Invalid JWT signature → 403."""
    bad_token = _TOKEN_A[:-4] + 'XXXX'
    resp = client.get('/jobs/some-id', headers={'Authorization': f'Bearer {bad_token}'})
    assert resp.status_code == 403


def test_malformed_bearer_returns_403():
    """Non-Bearer Authorization header → 403."""
    resp = client.get('/jobs/some-id', headers={'Authorization': 'Basic dXNlcjpwYXNz'})
    assert resp.status_code == 403


def test_health_accessible_without_jwt():
    """Health check must not require JWT (PRD: all endpoints EXCEPT health)."""
    resp = client.get('/health')
    assert resp.status_code == 200


def test_valid_jwt_tenant_b_passes_auth():
    """Tenant B's JWT is valid on its own resources."""
    job_id = _post_job(_HEADERS_B)
    resp   = client.get(f'/jobs/{job_id}', headers=_HEADERS_B)
    assert resp.status_code == 200


# ── Rate limiter plan enforcement ─────────────────────────────────────────────

def test_rate_limiter_starter_plan_limit():
    from gst_ia_api.rate_limiter import get_limit_for_plan
    assert get_limit_for_plan('starter') == 60


def test_rate_limiter_professional_plan_limit():
    from gst_ia_api.rate_limiter import get_limit_for_plan
    assert get_limit_for_plan('professional') == 300


def test_rate_limiter_enterprise_plan_limit():
    from gst_ia_api.rate_limiter import get_limit_for_plan
    assert get_limit_for_plan('enterprise') == 1000
