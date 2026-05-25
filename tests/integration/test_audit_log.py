"""Integration tests for Phase 14 — Audit Log.

Tests the GET /audit/export endpoint end-to-end:
  - Returns NDJSON content type
  - Each line is valid JSON with expected fields
  - Tenant scoping: other tenants' events are not exposed
  - client_id filter works
  - Date range (from/to) filter works
  - Results sorted by created_at
  - Empty store returns empty body
  - Invalid date format returns 422
  - X-Total-Events header present
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from gst_ia_api.audit_logger import (
    ALL_EVENT_TYPES,
    EVENT_JOB_COMPLETED,
    EVENT_JOB_FAILED,
    EVENT_JOB_QUEUED,
    EVENT_JOB_STARTED,
    EVENT_RESULT_VIEWED,
    AuditLogger,
)
from gst_ia_api.routers.audit import _ndjson_stream, _serialise_record, router

# ── Test app fixture ──────────────────────────────────────────────────────────

@pytest.fixture()
def audit_logger() -> AuditLogger:
    return AuditLogger()


@pytest.fixture()
def app(audit_logger: AuditLogger) -> FastAPI:
    """FastAPI test app with audit router, injecting a fresh AuditLogger."""
    from fastapi import FastAPI
    from fastapi.routing import APIRoute

    test_app = FastAPI()

    # Override the default export_audit dependency to inject our test logger
    from gst_ia_api.routers import audit as audit_module

    original_default = audit_module._default_logger
    audit_module._default_logger = audit_logger
    test_app.include_router(router)

    yield test_app

    # Restore
    audit_module._default_logger = original_default


@pytest.fixture()
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


# ── Helpers ───────────────────────────────────────────────────────────────────

TENANT_A = str(uuid.uuid4())
TENANT_B = str(uuid.uuid4())
ACTOR    = str(uuid.uuid4())
CLIENT_X = str(uuid.uuid4())
CLIENT_Y = str(uuid.uuid4())


def _log(logger: AuditLogger, event_type: str, tenant_id: str = TENANT_A,
         client_id: str | None = None) -> None:
    logger.log_event(
        tenant_id=tenant_id,
        actor_id=ACTOR,
        event_type=event_type,
        event_data={'source': 'test'},
        client_id=client_id,
    )


def _parse_ndjson(body: str) -> list[dict]:
    lines = [l for l in body.strip().splitlines() if l]
    return [json.loads(l) for l in lines]


# ── Content type and basic shape ──────────────────────────────────────────────

def test_export_returns_ndjson_content_type(client: TestClient, audit_logger: AuditLogger):
    _log(audit_logger, EVENT_JOB_COMPLETED)
    resp = client.get('/audit/export', params={'tenant_id': TENANT_A})
    assert resp.status_code == 200
    assert 'ndjson' in resp.headers['content-type']


def test_export_each_line_is_valid_json(client: TestClient, audit_logger: AuditLogger):
    _log(audit_logger, EVENT_JOB_QUEUED)
    _log(audit_logger, EVENT_JOB_STARTED)
    resp = client.get('/audit/export', params={'tenant_id': TENANT_A})
    rows = _parse_ndjson(resp.text)
    assert len(rows) == 2
    for row in rows:
        assert 'id' in row
        assert 'event_type' in row
        assert 'created_at' in row
        assert 'tenant_id' in row
        assert 'event_data' in row


def test_export_empty_store_returns_empty_body(client: TestClient):
    resp = client.get('/audit/export', params={'tenant_id': TENANT_A})
    assert resp.status_code == 200
    assert resp.text.strip() == ''


def test_export_x_total_events_header(client: TestClient, audit_logger: AuditLogger):
    _log(audit_logger, EVENT_JOB_COMPLETED)
    _log(audit_logger, EVENT_JOB_FAILED)
    resp = client.get('/audit/export', params={'tenant_id': TENANT_A})
    assert resp.headers.get('x-total-events') == '2'


# ── Tenant isolation ──────────────────────────────────────────────────────────

def test_export_tenant_scoped(client: TestClient, audit_logger: AuditLogger):
    _log(audit_logger, EVENT_JOB_COMPLETED, tenant_id=TENANT_A)
    _log(audit_logger, EVENT_JOB_COMPLETED, tenant_id=TENANT_B)
    resp = client.get('/audit/export', params={'tenant_id': TENANT_A})
    rows = _parse_ndjson(resp.text)
    assert len(rows) == 1
    assert rows[0]['tenant_id'] == TENANT_A


def test_export_other_tenant_sees_empty(client: TestClient, audit_logger: AuditLogger):
    _log(audit_logger, EVENT_JOB_COMPLETED, tenant_id=TENANT_A)
    resp = client.get('/audit/export', params={'tenant_id': TENANT_B})
    assert resp.text.strip() == ''


# ── client_id filter ──────────────────────────────────────────────────────────

def test_export_filters_by_client_id(client: TestClient, audit_logger: AuditLogger):
    _log(audit_logger, EVENT_JOB_COMPLETED, client_id=CLIENT_X)
    _log(audit_logger, EVENT_JOB_COMPLETED, client_id=CLIENT_Y)
    resp = client.get('/audit/export', params={'tenant_id': TENANT_A, 'client_id': CLIENT_X})
    rows = _parse_ndjson(resp.text)
    assert len(rows) == 1
    assert rows[0]['client_id'] == CLIENT_X


# ── Date range filter ─────────────────────────────────────────────────────────

def test_export_from_filter(client: TestClient, audit_logger: AuditLogger):
    # Log two events; use from= to exclude the first
    _log(audit_logger, EVENT_JOB_QUEUED)
    # Log second event slightly later
    _log(audit_logger, EVENT_JOB_STARTED)
    all_resp = client.get('/audit/export', params={'tenant_id': TENANT_A})
    all_rows = _parse_ndjson(all_resp.text)
    assert len(all_rows) == 2

    # Use the created_at of the second event as 'from' date
    second_ts = datetime.fromisoformat(all_rows[1]['created_at']).date().isoformat()
    from_resp = client.get('/audit/export', params={'tenant_id': TENANT_A, 'from': second_ts})
    from_rows = _parse_ndjson(from_resp.text)
    # Should include at least the second event
    ids = [r['id'] for r in from_rows]
    assert all_rows[1]['id'] in ids


def test_export_to_filter(client: TestClient, audit_logger: AuditLogger):
    _log(audit_logger, EVENT_JOB_QUEUED)
    _log(audit_logger, EVENT_JOB_STARTED)
    all_resp = client.get('/audit/export', params={'tenant_id': TENANT_A})
    all_rows = _parse_ndjson(all_resp.text)
    first_date = datetime.fromisoformat(all_rows[0]['created_at']).date().isoformat()
    # to=first_date should include at least the first event
    to_resp = client.get('/audit/export', params={'tenant_id': TENANT_A, 'to': first_date})
    to_rows = _parse_ndjson(to_resp.text)
    ids = [r['id'] for r in to_rows]
    assert all_rows[0]['id'] in ids


# ── Sort order ────────────────────────────────────────────────────────────────

def test_export_sorted_by_created_at(client: TestClient, audit_logger: AuditLogger):
    for et in [EVENT_JOB_QUEUED, EVENT_JOB_STARTED, EVENT_JOB_COMPLETED, EVENT_RESULT_VIEWED]:
        _log(audit_logger, et)
    resp = client.get('/audit/export', params={'tenant_id': TENANT_A})
    rows = _parse_ndjson(resp.text)
    timestamps = [r['created_at'] for r in rows]
    assert timestamps == sorted(timestamps)


# ── Invalid input handling ────────────────────────────────────────────────────

def test_export_invalid_from_date_returns_422(client: TestClient):
    resp = client.get('/audit/export', params={'tenant_id': TENANT_A, 'from': 'not-a-date'})
    assert resp.status_code == 422


def test_export_invalid_to_date_returns_422(client: TestClient):
    resp = client.get('/audit/export', params={'tenant_id': TENANT_A, 'to': '2024/01/01'})
    assert resp.status_code == 422


# ── _serialise_record unit ────────────────────────────────────────────────────

def test_serialise_record_produces_valid_json(audit_logger: AuditLogger):
    ev = audit_logger.log_event(
        tenant_id=TENANT_A,
        actor_id=ACTOR,
        event_type=EVENT_JOB_COMPLETED,
        event_data={'ok': True},
    )
    record = audit_logger._store[-1]
    line = _serialise_record(record)
    parsed = json.loads(line)
    assert parsed['event_type'] == EVENT_JOB_COMPLETED
    assert 'created_at' in parsed


def test_ndjson_stream_yields_one_line_per_record(audit_logger: AuditLogger):
    for et in [EVENT_JOB_QUEUED, EVENT_JOB_STARTED]:
        audit_logger.log_event(
            tenant_id=TENANT_A, actor_id=ACTOR,
            event_type=et, event_data={},
        )
    records = audit_logger.get_events(tenant_id=TENANT_A)
    lines = list(_ndjson_stream(records))
    assert len(lines) == 2
    for line in lines:
        assert line.endswith('\n')
        json.loads(line.strip())
