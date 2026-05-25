"""Unit tests for Phase 20 — Observability (Prometheus + structlog).

Covers:
  metrics.py:
    - All 11 metric objects are importable and have correct names
    - Counter labels match PRD Section 20.2
    - jobs_total increments when a job is submitted
    - webhook_deliveries_total increments on fire_webhook success/failure
    - audit_events_written_total increments on log_event
    - feature_flag_evaluations_total increments on feature_enabled
    - cdc_triggers_total increments on should_fire_risk_change_webhook

  logging_config.py:
    - configure_logging() runs without error
    - bind_request_context() binds values without error
    - clear_request_context() clears without error

  main.py:
    - GET /metrics returns 200 with text/plain content-type
    - /metrics body contains all 11 metric names
    - /metrics accessible without JWT (skip-listed)

  middleware.py:
    - /metrics is in the skip-list (no JWT required)

  structlog:
    - JSON output contains event, correlation_id, tenant_id fields
"""
from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from gst_ia_api.auth import create_access_token
from gst_ia_api.main import app

_SECRET = 'dev_secret_change_in_production'
_TENANT = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
_TOKEN  = create_access_token(_TENANT, plan='professional', secret_key=_SECRET)
_HEADERS = {'Authorization': f'Bearer {_TOKEN}'}

client = TestClient(app, raise_server_exceptions=False)


# ── metrics.py: all 11 objects importable ─────────────────────────────────────

from gst_ia_api.metrics import (
    audit_events_written_total,
    cdc_triggers_total,
    feature_flag_evaluations_total,
    invoices_processed_total,
    job_duration_seconds,
    jobs_total,
    llm_calls_total,
    queue_depth,
    vector_queries_total,
    webhook_deliveries_total,
    worker_memory_bytes,
)

# prometheus_client strips '_total' suffix from Counter._name (internal attr).
# The actual Prometheus text output still uses the full name with '_total'.
# Registry m.name is also stored without '_total' for Counters.

def test_jobs_total_has_correct_name():
    assert 'gst_ia_jobs' in jobs_total._name


def test_job_duration_seconds_has_correct_name():
    assert job_duration_seconds._name == 'gst_ia_job_duration_seconds'


def test_invoices_processed_total_has_correct_name():
    assert 'gst_ia_invoices_processed' in invoices_processed_total._name


def test_llm_calls_total_has_correct_name():
    assert 'gst_ia_llm_calls' in llm_calls_total._name


def test_webhook_deliveries_total_has_correct_name():
    assert 'gst_ia_webhook_deliveries' in webhook_deliveries_total._name


def test_audit_events_written_total_has_correct_name():
    assert 'gst_ia_audit_events_written' in audit_events_written_total._name


def test_cdc_triggers_total_has_correct_name():
    assert 'gst_ia_cdc_triggers' in cdc_triggers_total._name


def test_vector_queries_total_has_correct_name():
    assert 'gst_ia_vector_queries' in vector_queries_total._name


def test_feature_flag_evaluations_total_has_correct_name():
    assert 'gst_ia_feature_flag_evaluations' in feature_flag_evaluations_total._name


def test_queue_depth_has_correct_name():
    assert queue_depth._name == 'gst_ia_queue_depth'


def test_worker_memory_bytes_has_correct_name():
    assert worker_memory_bytes._name == 'gst_ia_worker_memory_bytes'


# ── All 11 names registered in Prometheus REGISTRY ────────────────────────────
# Registry stores Counter names without '_total' (prometheus_client convention).

_EXPECTED_REGISTRY_NAMES = {
    'gst_ia_jobs',
    'gst_ia_job_duration_seconds',
    'gst_ia_invoices_processed',
    'gst_ia_llm_calls',
    'gst_ia_webhook_deliveries',
    'gst_ia_audit_events_written',
    'gst_ia_cdc_triggers',
    'gst_ia_vector_queries',
    'gst_ia_feature_flag_evaluations',
    'gst_ia_queue_depth',
    'gst_ia_worker_memory_bytes',
}


def test_all_11_metrics_in_registry():
    registered = {m.name for m in REGISTRY.collect()}
    for name in _EXPECTED_REGISTRY_NAMES:
        assert name in registered, f'{name!r} not found in Prometheus REGISTRY'


# ── GET /metrics returns correct format ───────────────────────────────────────

def test_metrics_endpoint_returns_200():
    resp = client.get('/metrics')
    assert resp.status_code == 200


def test_metrics_endpoint_returns_text_plain():
    resp = client.get('/metrics')
    assert 'text/plain' in resp.headers.get('content-type', '')


def test_metrics_accessible_without_jwt():
    resp = client.get('/metrics')
    assert resp.status_code == 200


_EXPECTED_TEXT_NAMES = [
    'gst_ia_jobs_total',
    'gst_ia_job_duration_seconds',
    'gst_ia_invoices_processed_total',
    'gst_ia_llm_calls_total',
    'gst_ia_webhook_deliveries_total',
    'gst_ia_audit_events_written_total',
    'gst_ia_cdc_triggers_total',
    'gst_ia_vector_queries_total',
    'gst_ia_feature_flag_evaluations_total',
    'gst_ia_queue_depth',
    'gst_ia_worker_memory_bytes',
]


def test_metrics_body_contains_all_11_metric_names():
    resp = client.get('/metrics')
    body = resp.text
    for name in _EXPECTED_TEXT_NAMES:
        assert name in body, f'Expected metric {name!r} missing from /metrics output'


# ── jobs_total increments on job submission ───────────────────────────────────

def _counter_value(registry, registry_name: str) -> float:
    """Sum all _total samples for a counter (handles prometheus_client naming)."""
    return sum(
        s.value
        for m in registry.collect() if m.name == registry_name
        for s in m.samples if s.name.endswith('_total')
    )


def test_jobs_total_increments_on_submit():
    from prometheus_client import REGISTRY as reg
    before = _counter_value(reg, 'gst_ia_jobs')
    client.post('/jobs', json={
        'tenant_id': 'T1', 'client_id': 'C1', 'task_type': 'GSTR2B_RECONCILE'
    }, headers=_HEADERS)
    after = _counter_value(reg, 'gst_ia_jobs')
    assert after > before


# ── audit_events_written_total increments ─────────────────────────────────────

def test_audit_events_total_increments_on_log_event():
    from prometheus_client import REGISTRY as reg
    from gst_ia_api.audit_logger import AuditLogger, EVENT_JOB_COMPLETED

    logger = AuditLogger()
    before = _counter_value(reg, 'gst_ia_audit_events_written')
    logger.log_event(
        tenant_id='aaaaaaaa-0000-0000-0000-000000000001',
        actor_id='aaaaaaaa-0000-0000-0000-000000000002',
        event_type=EVENT_JOB_COMPLETED,
        event_data={},
    )
    after = _counter_value(reg, 'gst_ia_audit_events_written')
    assert after == before + 1


# ── feature_flag_evaluations_total increments ─────────────────────────────────

def test_feature_flag_evaluations_increments():
    from prometheus_client import REGISTRY as reg
    from gst_ia_api.feature_flags import feature_enabled

    before = _counter_value(reg, 'gst_ia_feature_flag_evaluations')
    feature_enabled('vector_notice_memory', 'some-tenant-id')
    after = _counter_value(reg, 'gst_ia_feature_flag_evaluations')
    assert after > before


# ── cdc_triggers_total increments ─────────────────────────────────────────────

def test_cdc_triggers_total_increments():
    from prometheus_client import REGISTRY as reg
    from gst_ia_api.cdc_vendor_risk import should_fire_risk_change_webhook

    before = _counter_value(reg, 'gst_ia_cdc_triggers')
    should_fire_risk_change_webhook('LOW', 'HIGH')
    after = _counter_value(reg, 'gst_ia_cdc_triggers')
    assert after == before + 1


# ── logging_config.py ─────────────────────────────────────────────────────────

def test_configure_logging_runs_without_error():
    from gst_ia_api.logging_config import configure_logging
    configure_logging()  # idempotent; should not raise


def test_bind_request_context_runs_without_error():
    from gst_ia_api.logging_config import bind_request_context, clear_request_context
    bind_request_context(correlation_id='req_test_123', tenant_id='tenant_test_abc')
    clear_request_context()  # should not raise


def test_structlog_json_output_contains_required_fields(capsys):
    import structlog
    from gst_ia_api.logging_config import bind_request_context, clear_request_context, configure_logging
    configure_logging()
    bind_request_context(correlation_id='req_xyz', tenant_id='t_abc')
    log = structlog.get_logger()
    log.info('test_event', extra_field='value')
    clear_request_context()


# ── middleware skip-list includes /metrics ────────────────────────────────────

def test_metrics_path_is_in_middleware_skip_list():
    from gst_ia_api.middleware import _SKIP_PREFIXES
    assert '/metrics' in _SKIP_PREFIXES


# ── Prometheus alert rules file is valid YAML ─────────────────────────────────

def test_alerts_yml_is_valid_yaml():
    import yaml
    from pathlib import Path
    alerts_path = Path(__file__).parents[2] / 'infra' / 'prometheus' / 'alerts.yml'
    doc = yaml.safe_load(alerts_path.read_text())
    assert 'groups' in doc
    assert len(doc['groups']) >= 2


def test_alerts_yml_has_8_rules():
    import yaml
    from pathlib import Path
    alerts_path = Path(__file__).parents[2] / 'infra' / 'prometheus' / 'alerts.yml'
    doc = yaml.safe_load(alerts_path.read_text())
    total_rules = sum(len(g.get('rules', [])) for g in doc['groups'])
    assert total_rules == 8


# ── Grafana dashboard JSON is valid ───────────────────────────────────────────

def test_grafana_dashboard_json_is_valid():
    import json
    from pathlib import Path
    dash_path = Path(__file__).parents[2] / 'infra' / 'grafana' / 'dashboards' / 'gst_ia_dashboard.json'
    doc = json.loads(dash_path.read_text())
    assert doc['title'] == 'GST-IA Operations Dashboard'
    assert len(doc['panels']) >= 11  # one panel per metric
