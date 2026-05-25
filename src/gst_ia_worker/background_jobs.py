"""Background intelligence jobs — Celery Beat tasks.

Four scheduled tasks:
  pre_reconciliation_alert  — 12th @ 08:00  (after GSTR-1 deadline on 11th)
  itc_trend_report          — 1st  @ 09:00  (monthly ITC recovery trend)
  notice_deadline_check     — daily @ 08:00 (URGENT ≤3 days, WARNING ≤7 days)
  cleanup_expired_jobs      — nightly @ 02:00 (never deletes audit_events)

Each task has a testable core function (injectable deps) and a Celery entry-point
that wires real infrastructure. Tests only exercise the core functions.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Callable, List, Optional

logger = logging.getLogger(__name__)

# ── Urgency thresholds (PRD Section 14.3) ─────────────────────────────────────

URGENT_DAYS  = 3
WARNING_DAYS = 7

# ── Trend labels ───────────────────────────────────────────────────────────────

TREND_IMPROVING     = 'improving'
TREND_STABLE        = 'stable'
TREND_DETERIORATING = 'deteriorating'

# ── Minimum change % to break out of 'stable' ─────────────────────────────────

_TREND_THRESHOLD_PCT = Decimal('5')


# ── Lightweight domain objects (no ORM dependency) ────────────────────────────

@dataclass
class VendorRiskRow:
    """Minimal vendor risk record for pre-reconciliation alert."""
    tenant_id:    str
    client_id:    str
    vendor_gstin: str
    vendor_name:  str
    risk_tier:    str  # 'HIGH' | 'MEDIUM' | 'LOW'


@dataclass
class ITCMonthlyRow:
    """One month of ITC data for a client."""
    client_id:         str
    period:            str      # MMYYYY
    itc_matched_inr:   Decimal
    itc_at_risk_inr:   Decimal


@dataclass
class NoticeDeadlineRow:
    """Upcoming notice with a response deadline."""
    job_id:           str
    tenant_id:        str
    client_id:        str
    notice_type:      str
    notice_reference: str
    notice_deadline:  date
    notice_filed:     bool = False


@dataclass
class ExpiredJobRow:
    """Expired job record ready for cleanup."""
    job_id:      str
    tenant_id:   str
    input_files: List[str] = field(default_factory=list)  # S3 keys


# ── Core logic — pre_reconciliation_alert ─────────────────────────────────────

def run_pre_reconciliation_alert(
    *,
    vendor_rows: List[VendorRiskRow],
    fire_webhook_fn: Callable,
) -> int:
    """Fire HIGH_RISK_DETECTED webhooks for every client that has HIGH-risk vendors.

    Groups vendor_rows by (tenant_id, client_id). Only HIGH-tier vendors trigger
    a webhook. Returns the number of webhooks fired.
    """
    groups: dict[tuple[str, str], list[VendorRiskRow]] = defaultdict(list)
    for row in vendor_rows:
        if row.risk_tier == 'HIGH':
            groups[(row.tenant_id, row.client_id)].append(row)

    webhooks_fired = 0
    for (tenant_id, client_id), high_risk in groups.items():
        fire_webhook_fn(
            tenant_id=tenant_id,
            client_id=client_id,
            event_type='high_risk_detected',
            payload={
                'message': f'{len(high_risk)} vendors are known late filers.',
                'vendors': [r.vendor_name for r in high_risk],
                'context': 'Pre-reconciliation warning for this month',
            },
        )
        webhooks_fired += 1

    logger.info('pre_reconciliation_alert: fired %d webhooks', webhooks_fired)
    return webhooks_fired


# ── Core logic — itc_trend_report ─────────────────────────────────────────────

def _period_sort_key(row: ITCMonthlyRow) -> int:
    """Convert MMYYYY to YYYYMM int for chronological sorting."""
    mm = row.period[:2]
    yyyy = row.period[2:]
    return int(yyyy + mm)


def compute_trend(itc_amounts: List[Decimal]) -> str:
    """Return TREND_IMPROVING / TREND_STABLE / TREND_DETERIORATING.

    Compares the average of the last 3 months against the average of all
    earlier months. A change of ≥5% in either direction breaks out of stable.
    """
    if len(itc_amounts) < 2:
        return TREND_STABLE

    recent   = itc_amounts[-3:]
    historic = itc_amounts[:-3] or itc_amounts[:1]

    recent_avg   = sum(recent,   Decimal('0')) / Decimal(len(recent))
    historic_avg = sum(historic, Decimal('0')) / Decimal(len(historic))

    if historic_avg == Decimal('0'):
        return TREND_STABLE

    change_pct = (recent_avg - historic_avg) / historic_avg * Decimal('100')
    if change_pct >= _TREND_THRESHOLD_PCT:
        return TREND_IMPROVING
    if change_pct <= -_TREND_THRESHOLD_PCT:
        return TREND_DETERIORATING
    return TREND_STABLE


def run_itc_trend_report(
    *,
    itc_rows: List[ITCMonthlyRow],
    fire_webhook_fn: Callable,
) -> int:
    """Compute per-client ITC trend and fire one webhook per client.

    Returns the number of webhooks fired.
    """
    client_rows: dict[str, list[ITCMonthlyRow]] = defaultdict(list)
    for row in itc_rows:
        client_rows[row.client_id].append(row)

    webhooks_fired = 0
    for client_id, rows in client_rows.items():
        rows.sort(key=_period_sort_key)
        amounts = [r.itc_matched_inr for r in rows]
        trend   = compute_trend(amounts)

        fire_webhook_fn(
            event_type='job.completed',
            payload={
                'client_id':              client_id,
                'trend':                  trend,
                'periods_analysed':       len(rows),
                'latest_itc_matched_inr': str(amounts[-1]) if amounts else '0',
            },
        )
        webhooks_fired += 1

    logger.info('itc_trend_report: fired %d webhooks', webhooks_fired)
    return webhooks_fired


# ── Core logic — notice_deadline_check ────────────────────────────────────────

def run_notice_deadline_check(
    *,
    notice_rows: List[NoticeDeadlineRow],
    fire_webhook_fn: Callable,
    today: Optional[date] = None,
) -> int:
    """Fire NOTICE_DEADLINE webhooks for notices due within WARNING_DAYS.

    Urgency is URGENT if ≤ URGENT_DAYS, WARNING if ≤ WARNING_DAYS.
    Already-filed notices are skipped. Returns the number of webhooks fired.
    """
    today   = today or date.today()
    cutoff  = today + timedelta(days=WARNING_DAYS)

    webhooks_fired = 0
    for row in notice_rows:
        if row.notice_filed:
            continue
        if row.notice_deadline > cutoff:
            continue

        days_remaining = (row.notice_deadline - today).days
        urgency = 'URGENT' if days_remaining <= URGENT_DAYS else 'WARNING'

        fire_webhook_fn(
            tenant_id=row.tenant_id,
            client_id=row.client_id,
            event_type='notice.deadline',
            payload={
                'notice_type':    row.notice_type,
                'reference':      row.notice_reference,
                'days_remaining': days_remaining,
                'urgency':        urgency,
            },
        )
        webhooks_fired += 1

    logger.info('notice_deadline_check: fired %d webhooks', webhooks_fired)
    return webhooks_fired


# ── Core logic — cleanup_expired_jobs ─────────────────────────────────────────

def run_cleanup_expired_jobs(
    *,
    expired_rows: List[ExpiredJobRow],
    delete_s3_fn: Callable,
    delete_job_fn: Callable,
) -> int:
    """Delete S3 input files and job DB records for expired jobs.

    audit_events are intentionally NOT touched — 3-year regulatory retention.
    Returns the number of jobs cleaned up.
    """
    deleted = 0
    for row in expired_rows:
        if row.input_files:
            delete_s3_fn(row.input_files)
        delete_job_fn(row.job_id)
        deleted += 1

    logger.info('cleanup_expired_jobs: deleted %d expired jobs', deleted)
    return deleted


# ── Celery task entry-points ───────────────────────────────────────────────────
# These are registered with Celery and use real infrastructure.
# They import lazily to avoid DB/S3 connections at module load time.

def pre_reconciliation_alert() -> int:
    """Celery task: fire HIGH_RISK_DETECTED webhooks on the 12th."""
    from gst_ia_api.webhook_delivery import fire_webhook, WebhookEvent
    raise NotImplementedError(
        'Wire real DB query for vendor_risk_scores before deploying.'
    )


def itc_trend_report() -> int:
    """Celery task: compute ITC trend and fire per-client webhooks on the 1st."""
    raise NotImplementedError(
        'Wire real DB query for vendor_history before deploying.'
    )


def notice_deadline_check() -> int:
    """Celery task: fire NOTICE_DEADLINE webhooks daily at 08:00."""
    raise NotImplementedError(
        'Wire real DB query for analysis_jobs before deploying.'
    )


def cleanup_expired_jobs() -> int:
    """Celery task: delete S3 files and job records nightly at 02:00."""
    raise NotImplementedError(
        'Wire real DB query, S3 client, and delete callbacks before deploying.'
    )
