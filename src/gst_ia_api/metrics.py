"""Prometheus metrics registry for GST-IA API.

All 11 metrics from PRD Section 20.2. Import and increment from wherever
the event occurs; never instantiate new metrics outside this module.

Note: llm_calls_total is defined in gst_ia_core.llm_router (where it is
incremented) and re-exported here so callers have a single import point.
"""
from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

# llm_calls_total lives in gst_ia_core.llm_router to avoid duplicate
# registration since the core library creates it at import time.
from gst_ia_core.llm_router import llm_calls_total  # noqa: F401 — re-export

# ── Counters ───────────────────────────────────────────────────────────────────

jobs_total = Counter(
    'gst_ia_jobs_total',
    'Total analysis jobs submitted',
    ['task', 'status', 'tenant_plan'],
)

invoices_processed_total = Counter(
    'gst_ia_invoices_processed_total',
    'Total invoices processed by matching engine',
    ['task'],
)

webhook_deliveries_total = Counter(
    'gst_ia_webhook_deliveries_total',
    'Total webhook delivery attempts',
    ['event_type', 'status'],
)

audit_events_written_total = Counter(
    'gst_ia_audit_events_written_total',
    'Total audit events appended',
    ['event_type'],
)

cdc_triggers_total = Counter(
    'gst_ia_cdc_triggers_total',
    'Total CDC trigger firings (vendor_history inserts processed)',
)

vector_queries_total = Counter(
    'gst_ia_vector_queries_total',
    'Total pgvector similarity queries for notice retrieval',
    ['notice_type'],
)

feature_flag_evaluations_total = Counter(
    'gst_ia_feature_flag_evaluations_total',
    'Total feature flag evaluations',
    ['flag', 'result'],
)

# ── Histograms ─────────────────────────────────────────────────────────────────

job_duration_seconds = Histogram(
    'gst_ia_job_duration_seconds',
    'End-to-end job processing duration in seconds',
    ['task', 'status'],
    buckets=(1, 5, 10, 20, 30, 45, 60, 90, 120, 180, 300),
)

# ── Gauges ─────────────────────────────────────────────────────────────────────

queue_depth = Gauge(
    'gst_ia_queue_depth',
    'Current number of jobs waiting in the background task queue',
)

worker_memory_bytes = Gauge(
    'gst_ia_worker_memory_bytes',
    'RSS memory usage of the current worker process in bytes',
)
