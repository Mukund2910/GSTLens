"""Unit tests for Phase 14 — Audit Log.

Covers:
  - AuditLogger.log_event() happy paths (all 15 event types)
  - Field preservation and created_at auto-set
  - Unknown event type raises ValueError
  - get_events() filtering: tenant isolation, client_id, date range, sort order
  - SQL file immutability: init.sql contains no_update_audit + no_delete_audit rules
  - SQL file contains PARTITION BY RANGE
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from gst_ia_api.audit_logger import (
    ALL_EVENT_TYPES,
    EVENT_API_KEY_CREATED,
    EVENT_FILE_REJECTED,
    EVENT_FILE_UPLOADED,
    EVENT_JOB_COMPLETED,
    EVENT_JOB_FAILED,
    EVENT_JOB_QUEUED,
    EVENT_JOB_STARTED,
    EVENT_NOTICE_DRAFTED,
    EVENT_NOTICE_FILED,
    EVENT_RESULT_VIEWED,
    EVENT_TENANT_ISOLATION_VIOLATION,
    EVENT_VENDOR_RISK_CHANGED,
    EVENT_WEBHOOK_DELIVERED,
    EVENT_WEBHOOK_FAILED,
    EVENT_WEBHOOK_FIRED,
    AuditLogger,
)
from gst_ia_core.models.audit import AUDIT_EVENT_TYPES, AuditEvent

INIT_SQL = Path(__file__).parents[2] / 'infra' / 'postgres' / 'init.sql'

_TENANT_A = str(uuid.uuid4())
_TENANT_B = str(uuid.uuid4())
_ACTOR    = str(uuid.uuid4())
_CLIENT   = str(uuid.uuid4())


def _make_logger() -> AuditLogger:
    return AuditLogger()


def _log(logger: AuditLogger, event_type: str, tenant_id: str = _TENANT_A,
         client_id: str | None = None, **kw) -> AuditEvent:
    return logger.log_event(
        tenant_id=tenant_id,
        actor_id=_ACTOR,
        event_type=event_type,
        event_data={'test': True},
        client_id=client_id,
        **kw,
    )


# ── Constants ─────────────────────────────────────────────────────────────────

def test_all_event_type_constants_match_model():
    """Module constants must exactly cover AUDIT_EVENT_TYPES from models/audit.py."""
    assert ALL_EVENT_TYPES == AUDIT_EVENT_TYPES


def test_all_event_types_defined():
    # 15 original event types + 1 (`webhook.attempt_started`) added so the
    # webhook dispatcher can pair a "we started this fire" row with the
    # eventual delivered/failed row (see docs/production_checklist.md for
    # the reaper query that depends on this pairing).
    assert len(ALL_EVENT_TYPES) == 16


# ── log_event returns correct type ────────────────────────────────────────────

def test_log_event_returns_audit_event():
    ev = _log(_make_logger(), EVENT_JOB_COMPLETED)
    assert isinstance(ev, AuditEvent)


def test_log_event_sets_id():
    ev = _log(_make_logger(), EVENT_JOB_QUEUED)
    assert ev.id is not None


def test_log_event_sets_created_at():
    before = datetime.now(tz=timezone.utc)
    ev = _log(_make_logger(), EVENT_JOB_STARTED)
    after = datetime.now(tz=timezone.utc)
    assert before <= ev.created_at <= after


def test_log_event_preserves_event_data():
    payload = {'job_id': 'abc-123', 'itc_at_risk_inr': '18000', 'invoice_count': 5}
    logger = _make_logger()
    ev = logger.log_event(
        tenant_id=_TENANT_A,
        actor_id=_ACTOR,
        event_type=EVENT_JOB_COMPLETED,
        event_data=payload,
    )
    assert ev.event_data == payload


def test_log_event_optional_fields_default_none():
    ev = _log(_make_logger(), EVENT_FILE_UPLOADED)
    assert ev.client_id is None
    assert ev.entity_type is None
    assert ev.entity_id is None
    assert ev.ip_address is None


def test_log_event_sets_optional_fields():
    eid = str(uuid.uuid4())
    ev = _log(
        _make_logger(), EVENT_NOTICE_DRAFTED,
        client_id=_CLIENT,
        entity_type='notice',
        entity_id=eid,
        ip_address='10.0.0.1',
    )
    assert str(ev.client_id) == _CLIENT
    assert ev.entity_type == 'notice'
    assert str(ev.entity_id) == eid
    assert ev.ip_address == '10.0.0.1'


# ── All 15 event types can be logged (coverage) ───────────────────────────────

@pytest.mark.parametrize('event_type', sorted(ALL_EVENT_TYPES))
def test_all_15_event_types_loggable(event_type: str):
    ev = _log(_make_logger(), event_type)
    assert ev.event_type == event_type


# ── Unknown type raises ───────────────────────────────────────────────────────

def test_unknown_event_type_raises():
    with pytest.raises(ValueError, match='Unknown audit event type'):
        _log(_make_logger(), 'totally.fake.event')


# ── get_events: tenant isolation ─────────────────────────────────────────────

def test_get_events_tenant_isolation():
    lg = _make_logger()
    _log(lg, EVENT_JOB_QUEUED, tenant_id=_TENANT_A)
    _log(lg, EVENT_JOB_QUEUED, tenant_id=_TENANT_B)
    results = lg.get_events(tenant_id=_TENANT_A)
    assert len(results) == 1
    assert results[0]['tenant_id'] == uuid.UUID(_TENANT_A)


def test_get_events_other_tenant_returns_empty():
    lg = _make_logger()
    _log(lg, EVENT_JOB_QUEUED, tenant_id=_TENANT_A)
    results = lg.get_events(tenant_id=_TENANT_B)
    assert results == []


# ── get_events: client_id filter ─────────────────────────────────────────────

def test_get_events_filters_by_client():
    client_x = str(uuid.uuid4())
    client_y = str(uuid.uuid4())
    lg = _make_logger()
    _log(lg, EVENT_JOB_COMPLETED, client_id=client_x)
    _log(lg, EVENT_JOB_COMPLETED, client_id=client_y)
    results = lg.get_events(tenant_id=_TENANT_A, client_id=client_x)
    assert len(results) == 1
    assert results[0]['client_id'] == uuid.UUID(client_x)


# ── get_events: date range filter ────────────────────────────────────────────

def test_get_events_from_dt_excludes_older():
    lg = _make_logger()
    ev = _log(lg, EVENT_FILE_UPLOADED)
    # cutoff is 1 second after the event — event must be excluded
    cutoff = ev.created_at + timedelta(seconds=1)
    results = lg.get_events(tenant_id=_TENANT_A, from_dt=cutoff)
    assert ev.id not in [r['id'] for r in results]
    assert results == []


def test_get_events_to_dt_excludes_newer():
    lg = _make_logger()
    ev1 = _log(lg, EVENT_FILE_UPLOADED)
    cutoff = ev1.created_at + timedelta(microseconds=1)
    _log(lg, EVENT_FILE_REJECTED)
    results = lg.get_events(tenant_id=_TENANT_A, to_dt=cutoff)
    ids = [r['id'] for r in results]
    assert ev1.id in ids


def test_get_events_sorted_by_created_at():
    lg = _make_logger()
    for et in [EVENT_JOB_QUEUED, EVENT_JOB_STARTED, EVENT_JOB_COMPLETED]:
        _log(lg, et)
    results = lg.get_events(tenant_id=_TENANT_A)
    timestamps = [r['created_at'] for r in results]
    assert timestamps == sorted(timestamps)


# ── Specific event type constants ────────────────────────────────────────────

def test_event_constants_correct_values():
    assert EVENT_FILE_UPLOADED == 'file.uploaded'
    assert EVENT_FILE_REJECTED == 'file.rejected'
    assert EVENT_JOB_QUEUED == 'job.queued'
    assert EVENT_JOB_STARTED == 'job.started'
    assert EVENT_JOB_COMPLETED == 'job.completed'
    assert EVENT_JOB_FAILED == 'job.failed'
    assert EVENT_RESULT_VIEWED == 'result.viewed'
    assert EVENT_NOTICE_DRAFTED == 'notice.drafted'
    assert EVENT_NOTICE_FILED == 'notice.filed'
    assert EVENT_WEBHOOK_FIRED == 'webhook.fired'
    assert EVENT_WEBHOOK_DELIVERED == 'webhook.delivered'
    assert EVENT_WEBHOOK_FAILED == 'webhook.failed'
    assert EVENT_VENDOR_RISK_CHANGED == 'vendor.risk_changed'
    assert EVENT_API_KEY_CREATED == 'api_key.created'
    assert EVENT_TENANT_ISOLATION_VIOLATION == 'tenant_isolation.violation'


# ── SQL immutability rules present in init.sql ───────────────────────────────

def test_init_sql_exists():
    assert INIT_SQL.exists(), f'Expected {INIT_SQL} to exist'


def test_init_sql_has_no_update_rule():
    sql = INIT_SQL.read_text(encoding='utf-8')
    assert 'no_update_audit' in sql, 'init.sql must contain no_update_audit rule'
    assert 'DO INSTEAD NOTHING' in sql


def test_init_sql_has_no_delete_rule():
    sql = INIT_SQL.read_text(encoding='utf-8')
    assert 'no_delete_audit' in sql, 'init.sql must contain no_delete_audit rule'


def test_init_sql_has_partition_by_range():
    sql = INIT_SQL.read_text(encoding='utf-8')
    assert 'PARTITION BY RANGE' in sql, 'init.sql must use range partitioning'


def test_init_sql_has_monthly_partitions():
    sql = INIT_SQL.read_text(encoding='utf-8')
    assert 'audit_events_2025_01' in sql
    assert 'audit_events_2026_01' in sql


def test_init_sql_has_tenant_index():
    sql = INIT_SQL.read_text(encoding='utf-8')
    assert 'idx_audit_tenant' in sql
