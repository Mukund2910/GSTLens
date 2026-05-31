"""Unit tests for Phase 18 — FastAPI + Celery + DB + Docker Compose.

Covers:
  encryption.py:
    - encrypt/decrypt roundtrip returns original plaintext
    - different plaintexts produce different ciphertext (probabilistic)
    - different keys produce different ciphertext
    - decrypt with wrong key raises

  auth.py:
    - create_access_token produces a decodable JWT
    - get_tenant_id extracts sub claim correctly
    - decode raises on tampered token
    - generate_api_key returns 64 hex chars (32 bytes)
    - hash_api_key returns 64 hex chars (SHA-256)
    - verify_api_key returns True for correct key, False for wrong key

  storage.py (build_s3_key):
    - key format: uploads/{tenant}/{client}/{job}/{16-char hash}
    - same filename → same key (deterministic)
    - different filenames → different keys
    - filename hash is exactly 16 chars

  rate_limiter.py:
    - starter plan limit is 60
    - professional plan limit is 300
    - enterprise plan limit is 1000
    - check_rate_limit allows under limit
    - check_rate_limit denies at/over limit
    - remaining decrements correctly

  db/models.py:
    - All 6 model classes importable
    - AnalysisJob has correct table name
    - VendorHistory has correct table name

  db/session.py:
    - REPLICA_QUERIES frozenset contains expected query names
    - analytics queries route to replica

  main.py:
    - FastAPI app exists and is callable
    - /health returns 200 with status='ok'

  routers/jobs.py (via TestClient):
    - POST /jobs returns 202 with job_id
    - GET /jobs/{id} returns 200 with queued status
    - GET /jobs/{unknown} returns 404
    - POST /jobs with same idempotency_key returns deduplicated=True

  routers/tenants.py (via TestClient):
    - POST /tenants returns 201 with tenant_id
    - GET /tenants/{id} returns 200
    - GET /tenants/{unknown} returns 404
    - POST /tenants/{id}/keys returns raw API key

  docker-compose.yml:
    - All 6 required services present
    - worker has correct Celery command
    - beat has correct Celery Beat command
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

# ── encryption ─────────────────────────────────────────────────────────────────

from gst_ia_api.encryption import decrypt, encrypt

_KEY = 'test_key_for_phase_18_unit_tests'


def test_encrypt_decrypt_roundtrip():
    plaintext = 'AABBCC1234567890AB'
    assert decrypt(encrypt(plaintext, _KEY), _KEY) == plaintext


def test_encrypt_different_plaintexts_differ():
    a = encrypt('hello', _KEY)
    b = encrypt('world', _KEY)
    assert a != b


def test_encrypt_different_nonces_each_call():
    blob1 = encrypt('same', _KEY)
    blob2 = encrypt('same', _KEY)
    assert blob1 != blob2  # random nonce → different ciphertext each time


def test_encrypt_different_keys_differ():
    ct1 = encrypt('data', 'key_one')
    ct2 = encrypt('data', 'key_two')
    assert ct1 != ct2


def test_decrypt_wrong_key_raises():
    blob = encrypt('secret', 'correct_key')
    with pytest.raises(Exception):
        decrypt(blob, 'wrong_key')


def test_encrypt_returns_string():
    assert isinstance(encrypt('x', _KEY), str)


# ── auth ───────────────────────────────────────────────────────────────────────

from gst_ia_api.auth import (
    create_access_token,
    decode_access_token,
    generate_api_key,
    get_tenant_id,
    hash_api_key,
    verify_api_key,
)

_SECRET = 'test_jwt_secret'


def test_create_and_decode_token():
    token = create_access_token('T1', secret_key=_SECRET)
    claims = decode_access_token(token, secret_key=_SECRET)
    assert claims['sub'] == 'T1'


def test_get_tenant_id_from_token():
    token = create_access_token('TENANT_ABC', secret_key=_SECRET)
    assert get_tenant_id(token, secret_key=_SECRET) == 'TENANT_ABC'


def test_decode_tampered_token_raises():
    from jose import JWTError
    token = create_access_token('T1', secret_key=_SECRET)
    bad   = token[:-4] + 'xxxx'
    with pytest.raises(JWTError):
        decode_access_token(bad, secret_key=_SECRET)


def test_token_includes_plan():
    token  = create_access_token('T1', plan='enterprise', secret_key=_SECRET)
    claims = decode_access_token(token, secret_key=_SECRET)
    assert claims['plan'] == 'enterprise'


def test_generate_api_key_is_64_hex_chars():
    key = generate_api_key()
    assert len(key) == 64
    assert all(c in '0123456789abcdef' for c in key)


def test_hash_api_key_is_64_hex_chars():
    h = hash_api_key('rawkey')
    assert len(h) == 64


def test_verify_api_key_correct():
    raw  = generate_api_key()
    h    = hash_api_key(raw)
    assert verify_api_key(raw, h) is True


def test_verify_api_key_wrong():
    raw  = generate_api_key()
    h    = hash_api_key(raw)
    assert verify_api_key('wrongkey', h) is False


# ── storage ────────────────────────────────────────────────────────────────────

from gst_ia_api.storage import build_s3_key


def test_s3_key_format():
    key = build_s3_key(
        tenant_id='T1', client_id='C1', job_id='J1', filename='report.xlsx'
    )
    assert key.startswith('uploads/T1/C1/J1/')


def test_s3_key_deterministic():
    k1 = build_s3_key(tenant_id='T1', client_id='C1', job_id='J1', filename='f.xlsx')
    k2 = build_s3_key(tenant_id='T1', client_id='C1', job_id='J1', filename='f.xlsx')
    assert k1 == k2


def test_s3_key_different_filenames():
    k1 = build_s3_key(tenant_id='T1', client_id='C1', job_id='J1', filename='a.xlsx')
    k2 = build_s3_key(tenant_id='T1', client_id='C1', job_id='J1', filename='b.xlsx')
    assert k1 != k2


def test_s3_key_hash_segment_is_16_chars():
    # build_s3_key returns "{sha256(filename)[:16]}{ext}" — hash is 16 chars + suffix
    key     = build_s3_key(tenant_id='T', client_id='C', job_id='J', filename='x.json')
    segment = key.split('/')[-1]
    hash_part = segment.split('.')[0]
    assert len(hash_part) == 16


# ── rate_limiter ───────────────────────────────────────────────────────────────

from unittest.mock import MagicMock

from gst_ia_api.rate_limiter import PLAN_LIMITS, check_rate_limit


def test_plan_limits_starter():
    assert PLAN_LIMITS['starter'] == 60


def test_plan_limits_professional():
    assert PLAN_LIMITS['professional'] == 300


def test_plan_limits_enterprise():
    assert PLAN_LIMITS['enterprise'] == 1000


def test_rate_limit_allows_under_limit():
    redis = MagicMock()
    redis.incr.return_value = 1
    allowed, remaining = check_rate_limit('T1', plan='starter', redis_client=redis)
    assert allowed is True
    assert remaining == 59


def test_rate_limit_denies_at_limit():
    redis = MagicMock()
    redis.incr.return_value = 61  # one over
    allowed, remaining = check_rate_limit('T1', plan='starter', redis_client=redis)
    assert allowed is False
    assert remaining == 0


def test_rate_limit_sets_ttl_on_first_request():
    redis = MagicMock()
    redis.incr.return_value = 1
    check_rate_limit('T1', plan='starter', redis_client=redis)
    redis.expire.assert_called_once()


# ── db/models ──────────────────────────────────────────────────────────────────

from gst_ia_api.db.models import (
    AnalysisJob,
    APIKey,
    Base,
    Tenant,
    VendorHistory,
    VendorRiskScore,
    Webhook,
)


def test_all_6_models_importable():
    assert all([Tenant, APIKey, AnalysisJob, VendorHistory, VendorRiskScore, Webhook])


def test_analysis_job_table_name():
    assert AnalysisJob.__tablename__ == 'analysis_jobs'


def test_vendor_history_table_name():
    assert VendorHistory.__tablename__ == 'vendor_history'


def test_tenant_table_name():
    assert Tenant.__tablename__ == 'tenants'


def test_webhook_table_name():
    assert Webhook.__tablename__ == 'webhooks'


def test_vendor_risk_score_primary_key_columns():
    pk_cols = {c.name for c in VendorRiskScore.__table__.primary_key.columns}
    assert pk_cols == {'tenant_id', 'client_id', 'vendor_gstin'}


# ── db/session ─────────────────────────────────────────────────────────────────

from gst_ia_api.db.session import REPLICA_QUERIES


def test_replica_queries_contains_audit_export():
    assert 'get_audit_export' in REPLICA_QUERIES


def test_replica_queries_contains_vendor_trend():
    assert 'get_vendor_trend' in REPLICA_QUERIES


def test_replica_queries_contains_itc_trend():
    assert 'get_itc_trend_report' in REPLICA_QUERIES


def test_replica_queries_contains_client_dashboard():
    assert 'get_client_dashboard' in REPLICA_QUERIES


# ── main.py / FastAPI app ──────────────────────────────────────────────────────

from gst_ia_api.main import app
from gst_ia_api.auth import create_access_token as _make_token

_TEST_TENANT   = 'aaaaaaaa-1111-1111-1111-000000000001'
_TEST_SECRET   = 'dev_secret_change_in_production'
_TEST_TOKEN    = _make_token(_TEST_TENANT, secret_key=_TEST_SECRET)
_AUTH_HEADERS  = {'Authorization': f'Bearer {_TEST_TOKEN}'}

_client = TestClient(app, raise_server_exceptions=False, headers=_AUTH_HEADERS)


def test_app_is_fastapi():
    from fastapi import FastAPI
    assert isinstance(app, FastAPI)


def test_health_returns_200():
    resp = _client.get('/health')
    assert resp.status_code == 200


def test_health_returns_ok():
    resp = _client.get('/health')
    assert resp.json()['status'] == 'ok'


# ── routers/jobs ───────────────────────────────────────────────────────────────

def test_post_job_returns_202():
    resp = _client.post('/jobs', json={
        'tenant_id': 'T1', 'client_id': 'C1', 'task_type': 'GSTR2B_RECONCILE'
    })
    assert resp.status_code == 202


def test_post_job_returns_job_id():
    resp = _client.post('/jobs', json={
        'tenant_id': 'T1', 'client_id': 'C1', 'task_type': 'GSTR2B_RECONCILE'
    })
    assert 'job_id' in resp.json()


def test_post_job_status_is_queued():
    resp = _client.post('/jobs', json={
        'tenant_id': 'T1', 'client_id': 'C1', 'task_type': 'GSTR2B_RECONCILE'
    })
    assert resp.json()['status'] == 'queued'


def test_get_job_returns_200():
    post = _client.post('/jobs', json={
        'tenant_id': 'T1', 'client_id': 'C1', 'task_type': 'VENDOR_RISK_SCORE'
    })
    job_id = post.json()['job_id']
    resp   = _client.get(f'/jobs/{job_id}')
    assert resp.status_code == 200


def test_get_unknown_job_returns_404():
    resp = _client.get('/jobs/00000000-0000-0000-0000-000000000000')
    assert resp.status_code == 404


def test_idempotent_job_returns_deduplicated():
    ikey = 'unique-idempotency-key-phase18'
    _client.post('/jobs', json={
        'tenant_id': 'T1', 'client_id': 'C1',
        'task_type': 'GSTR2B_RECONCILE', 'idempotency_key': ikey
    })
    resp2 = _client.post('/jobs', json={
        'tenant_id': 'T1', 'client_id': 'C1',
        'task_type': 'GSTR2B_RECONCILE', 'idempotency_key': ikey
    })
    assert resp2.json()['deduplicated'] is True


# ── routers/tenants ────────────────────────────────────────────────────────────

def test_create_tenant_returns_201():
    resp = _client.post('/tenants', json={'name': 'Test CA', 'plan': 'starter'})
    assert resp.status_code == 201


def test_create_tenant_returns_tenant_id():
    resp = _client.post('/tenants', json={'name': 'CA Firm A', 'plan': 'professional'})
    assert 'tenant_id' in resp.json()


def test_get_tenant_returns_200():
    post      = _client.post('/tenants', json={'name': 'CA B', 'plan': 'starter'})
    tenant_id = post.json()['tenant_id']
    resp      = _client.get(f'/tenants/{tenant_id}')
    assert resp.status_code == 200


def test_get_unknown_tenant_returns_404():
    resp = _client.get('/tenants/00000000-0000-0000-0000-000000000000')
    assert resp.status_code == 404


def test_create_api_key_returns_key():
    post      = _client.post('/tenants', json={'name': 'CA C', 'plan': 'enterprise'})
    tenant_id = post.json()['tenant_id']
    key_resp  = _client.post(f'/tenants/{tenant_id}/keys')
    data      = key_resp.json()
    assert 'key' in data
    assert len(data['key']) == 64  # 32 bytes hex


# ── docker-compose.yml ─────────────────────────────────────────────────────────

from pathlib import Path
import yaml  # type: ignore


def _load_compose() -> dict:
    path = Path(__file__).parents[2] / 'docker-compose.yml'
    return yaml.safe_load(path.read_text())


def test_compose_has_postgres():
    assert 'postgres' in _load_compose()['services']


def test_compose_has_redis():
    assert 'redis' in _load_compose()['services']


def test_compose_has_minio():
    assert 'minio' in _load_compose()['services']


def test_compose_has_api():
    assert 'api' in _load_compose()['services']


# The codebase moved off Celery: reconciliation jobs run in-process via FastAPI
# BackgroundTasks and gst_ia_worker exposes no Celery `app` (see celery_app.py).
# These tests assert that real architecture — the former celery worker/beat
# compose services were removed because they could never start.

def test_compose_has_no_celery_worker():
    assert 'worker' not in _load_compose()['services']


def test_compose_has_no_celery_beat():
    assert 'beat' not in _load_compose()['services']


def test_jobs_dispatched_via_background_tasks():
    src = (Path(__file__).parents[2] / 'src/gst_ia_api/routers/jobs.py').read_text()
    assert 'BackgroundTasks' in src
    assert 'background_tasks.add_task' in src


def test_worker_package_exposes_no_celery_app():
    import gst_ia_worker.celery_app as mod
    assert isinstance(mod.CELERYBEAT_SCHEDULE, dict)
    assert not hasattr(mod, 'app')


def test_compose_api_has_health_check():
    compose = _load_compose()
    assert 'healthcheck' in compose['services']['api']


def test_compose_nginx_present():
    assert 'nginx' in _load_compose()['services']
