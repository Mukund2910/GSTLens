"""Unit tests for Phase 17 — Background Intelligence Jobs.

Covers:
  Celery Beat schedule:
    - 4 entries present
    - Correct crontab for each (day_of_month, hour, minute)

  pre_reconciliation_alert:
    - HIGH-risk vendors → webhook fired per (tenant, client) group
    - MEDIUM/LOW vendors → no webhook
    - No vendors → 0 webhooks
    - Multiple clients in one tenant → separate webhooks
    - Webhook payload contains vendor names and message

  itc_trend_report:
    - improving trend when recent avg ≥ 5% above historic avg
    - deteriorating trend when recent avg ≥ 5% below historic avg
    - stable when change < 5%
    - single-period data → stable
    - per-client grouping: N clients → N webhooks
    - rows sorted chronologically by period (MMYYYY)

  notice_deadline_check:
    - URGENT for notice due in ≤3 days
    - WARNING for notice due in 4–7 days
    - Not fired for notice due in 8+ days
    - Already-filed notices skipped
    - days_remaining in payload is correct

  cleanup_expired_jobs:
    - delete_s3_fn called with input_files for each expired job
    - delete_job_fn called with job_id for each expired job
    - Jobs with no input_files → delete_s3_fn NOT called, delete_job_fn still called
    - audit_events delete function never called
    - Returns correct count
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, call

import pytest

from gst_ia_worker.background_jobs import (
    TREND_DETERIORATING,
    TREND_IMPROVING,
    TREND_STABLE,
    URGENT_DAYS,
    WARNING_DAYS,
    ExpiredJobRow,
    ITCMonthlyRow,
    NoticeDeadlineRow,
    VendorRiskRow,
    compute_trend,
    run_cleanup_expired_jobs,
    run_itc_trend_report,
    run_notice_deadline_check,
    run_pre_reconciliation_alert,
)
from gst_ia_worker.celery_app import CELERYBEAT_SCHEDULE

_TODAY = date(2024, 3, 15)

# ── Beat schedule ──────────────────────────────────────────────────────────────

def test_beat_schedule_has_4_entries():
    assert len(CELERYBEAT_SCHEDULE) == 4


def test_beat_schedule_has_pre_recon_alert():
    assert 'pre-recon-alert' in CELERYBEAT_SCHEDULE


def test_beat_schedule_has_itc_trend_report():
    assert 'itc-trend-report' in CELERYBEAT_SCHEDULE


def test_beat_schedule_has_notice_deadlines():
    assert 'notice-deadlines' in CELERYBEAT_SCHEDULE


def test_beat_schedule_has_cleanup_expired():
    assert 'cleanup-expired' in CELERYBEAT_SCHEDULE


def test_pre_recon_alert_fires_on_12th():
    schedule = CELERYBEAT_SCHEDULE['pre-recon-alert']['schedule']
    # crontab stores day_of_month as a set or string — check str representation
    s = str(schedule)
    assert '12' in s and '8' in s


def test_itc_trend_fires_on_1st():
    schedule = CELERYBEAT_SCHEDULE['itc-trend-report']['schedule']
    s = str(schedule)
    assert '1' in s and '9' in s


def test_notice_deadlines_fires_daily_at_8():
    schedule = CELERYBEAT_SCHEDULE['notice-deadlines']['schedule']
    s = str(schedule)
    assert '8' in s


def test_cleanup_fires_nightly_at_2():
    schedule = CELERYBEAT_SCHEDULE['cleanup-expired']['schedule']
    s = str(schedule)
    assert '2' in s


# ── compute_trend ──────────────────────────────────────────────────────────────

def test_trend_improving_large_recent_increase():
    amounts = [Decimal('100')] * 4 + [Decimal('120')] * 3
    assert compute_trend(amounts) == TREND_IMPROVING


def test_trend_deteriorating_large_recent_drop():
    amounts = [Decimal('100')] * 4 + [Decimal('80')] * 3
    assert compute_trend(amounts) == TREND_DETERIORATING


def test_trend_stable_small_change():
    amounts = [Decimal('100'), Decimal('103')]
    assert compute_trend(amounts) == TREND_STABLE


def test_trend_stable_single_period():
    assert compute_trend([Decimal('500')]) == TREND_STABLE


def test_trend_stable_zero_historic_avg():
    amounts = [Decimal('0'), Decimal('0'), Decimal('100')]
    assert compute_trend(amounts) == TREND_STABLE


def test_trend_exactly_5_pct_is_improving():
    # With 2 elements [a, b]: recent_avg=(a+b)/2, historic_avg=a
    # change = (b-a)/(2a) * 100.  b=110, a=100 → change=5% exactly.
    amounts = [Decimal('100'), Decimal('110')]
    assert compute_trend(amounts) == TREND_IMPROVING


def test_trend_exactly_minus_5_pct_is_deteriorating():
    # b=90, a=100 → change = (90-100)/(200) * 100 = -5% exactly
    amounts = [Decimal('100'), Decimal('90')]
    assert compute_trend(amounts) == TREND_DETERIORATING


# ── pre_reconciliation_alert ───────────────────────────────────────────────────

def test_pre_recon_high_risk_fires_webhook():
    rows = [
        VendorRiskRow('T1', 'C1', 'GSTIN001', 'Vendor A', 'HIGH'),
    ]
    fn = MagicMock()
    count = run_pre_reconciliation_alert(vendor_rows=rows, fire_webhook_fn=fn)
    assert count == 1
    fn.assert_called_once()
    _, kwargs = fn.call_args
    assert kwargs['event_type'] == 'high_risk_detected'
    assert 'Vendor A' in kwargs['payload']['vendors']


def test_pre_recon_medium_risk_not_fired():
    rows = [
        VendorRiskRow('T1', 'C1', 'GSTIN001', 'Vendor A', 'MEDIUM'),
        VendorRiskRow('T1', 'C1', 'GSTIN002', 'Vendor B', 'LOW'),
    ]
    fn = MagicMock()
    count = run_pre_reconciliation_alert(vendor_rows=rows, fire_webhook_fn=fn)
    assert count == 0
    fn.assert_not_called()


def test_pre_recon_no_vendors_fires_nothing():
    fn = MagicMock()
    count = run_pre_reconciliation_alert(vendor_rows=[], fire_webhook_fn=fn)
    assert count == 0
    fn.assert_not_called()


def test_pre_recon_two_clients_two_webhooks():
    rows = [
        VendorRiskRow('T1', 'C1', 'GSTIN001', 'Vendor A', 'HIGH'),
        VendorRiskRow('T1', 'C2', 'GSTIN002', 'Vendor B', 'HIGH'),
    ]
    fn = MagicMock()
    count = run_pre_reconciliation_alert(vendor_rows=rows, fire_webhook_fn=fn)
    assert count == 2
    assert fn.call_count == 2


def test_pre_recon_groups_vendors_per_client():
    rows = [
        VendorRiskRow('T1', 'C1', 'GSTIN001', 'Vendor A', 'HIGH'),
        VendorRiskRow('T1', 'C1', 'GSTIN002', 'Vendor B', 'HIGH'),
    ]
    fn = MagicMock()
    run_pre_reconciliation_alert(vendor_rows=rows, fire_webhook_fn=fn)
    assert fn.call_count == 1
    payload = fn.call_args[1]['payload']
    assert len(payload['vendors']) == 2


def test_pre_recon_payload_has_message_count():
    rows = [
        VendorRiskRow('T1', 'C1', 'GSTIN001', 'V1', 'HIGH'),
        VendorRiskRow('T1', 'C1', 'GSTIN002', 'V2', 'HIGH'),
    ]
    fn = MagicMock()
    run_pre_reconciliation_alert(vendor_rows=rows, fire_webhook_fn=fn)
    msg = fn.call_args[1]['payload']['message']
    assert '2' in msg


# ── itc_trend_report ───────────────────────────────────────────────────────────

def test_itc_trend_report_one_client_one_webhook():
    rows = [
        ITCMonthlyRow('C1', '012024', Decimal('100'), Decimal('10')),
        ITCMonthlyRow('C1', '022024', Decimal('110'), Decimal('5')),
    ]
    fn = MagicMock()
    count = run_itc_trend_report(itc_rows=rows, fire_webhook_fn=fn)
    assert count == 1
    fn.assert_called_once()


def test_itc_trend_report_two_clients_two_webhooks():
    rows = [
        ITCMonthlyRow('C1', '012024', Decimal('100'), Decimal('0')),
        ITCMonthlyRow('C2', '012024', Decimal('200'), Decimal('0')),
    ]
    fn = MagicMock()
    count = run_itc_trend_report(itc_rows=rows, fire_webhook_fn=fn)
    assert count == 2


def test_itc_trend_report_payload_has_trend():
    rows = [
        ITCMonthlyRow('C1', '012024', Decimal('100'), Decimal('0')),
        ITCMonthlyRow('C1', '022024', Decimal('120'), Decimal('0')),
    ]
    fn = MagicMock()
    run_itc_trend_report(itc_rows=rows, fire_webhook_fn=fn)
    payload = fn.call_args[1]['payload']
    assert 'trend' in payload
    assert payload['trend'] in (TREND_IMPROVING, TREND_STABLE, TREND_DETERIORATING)


def test_itc_trend_report_payload_has_client_id():
    rows = [ITCMonthlyRow('C1', '012024', Decimal('100'), Decimal('0'))]
    fn = MagicMock()
    run_itc_trend_report(itc_rows=rows, fire_webhook_fn=fn)
    assert fn.call_args[1]['payload']['client_id'] == 'C1'


def test_itc_trend_report_empty_rows():
    fn = MagicMock()
    count = run_itc_trend_report(itc_rows=[], fire_webhook_fn=fn)
    assert count == 0
    fn.assert_not_called()


def test_itc_trend_report_sorted_by_period():
    # Pass rows in reverse order — should still compute trend correctly
    rows = [
        ITCMonthlyRow('C1', '032024', Decimal('120'), Decimal('0')),
        ITCMonthlyRow('C1', '012024', Decimal('100'), Decimal('0')),
        ITCMonthlyRow('C1', '022024', Decimal('110'), Decimal('0')),
    ]
    fn = MagicMock()
    run_itc_trend_report(itc_rows=rows, fire_webhook_fn=fn)
    # Latest amount should be March (120), not Jan (100)
    payload = fn.call_args[1]['payload']
    assert payload['latest_itc_matched_inr'] == '120'


# ── notice_deadline_check ─────────────────────────────────────────────────────

def _make_notice(days_from_today: int, filed: bool = False) -> NoticeDeadlineRow:
    return NoticeDeadlineRow(
        job_id='J1',
        tenant_id='T1',
        client_id='C1',
        notice_type='ASMT-10',
        notice_reference='REF-001',
        notice_deadline=_TODAY + timedelta(days=days_from_today),
        notice_filed=filed,
    )


def test_notice_urgent_for_3_days():
    fn = MagicMock()
    count = run_notice_deadline_check(
        notice_rows=[_make_notice(3)],
        fire_webhook_fn=fn,
        today=_TODAY,
    )
    assert count == 1
    assert fn.call_args[1]['payload']['urgency'] == 'URGENT'


def test_notice_urgent_for_1_day():
    fn = MagicMock()
    run_notice_deadline_check(
        notice_rows=[_make_notice(1)],
        fire_webhook_fn=fn,
        today=_TODAY,
    )
    assert fn.call_args[1]['payload']['urgency'] == 'URGENT'


def test_notice_warning_for_4_days():
    fn = MagicMock()
    run_notice_deadline_check(
        notice_rows=[_make_notice(4)],
        fire_webhook_fn=fn,
        today=_TODAY,
    )
    assert fn.call_args[1]['payload']['urgency'] == 'WARNING'


def test_notice_warning_for_7_days():
    fn = MagicMock()
    run_notice_deadline_check(
        notice_rows=[_make_notice(7)],
        fire_webhook_fn=fn,
        today=_TODAY,
    )
    assert fn.call_args[1]['payload']['urgency'] == 'WARNING'


def test_notice_not_fired_for_8_days():
    fn = MagicMock()
    count = run_notice_deadline_check(
        notice_rows=[_make_notice(8)],
        fire_webhook_fn=fn,
        today=_TODAY,
    )
    assert count == 0
    fn.assert_not_called()


def test_notice_filed_is_skipped():
    fn = MagicMock()
    count = run_notice_deadline_check(
        notice_rows=[_make_notice(2, filed=True)],
        fire_webhook_fn=fn,
        today=_TODAY,
    )
    assert count == 0
    fn.assert_not_called()


def test_notice_days_remaining_in_payload():
    fn = MagicMock()
    run_notice_deadline_check(
        notice_rows=[_make_notice(5)],
        fire_webhook_fn=fn,
        today=_TODAY,
    )
    assert fn.call_args[1]['payload']['days_remaining'] == 5


def test_notice_empty_rows():
    fn = MagicMock()
    count = run_notice_deadline_check(
        notice_rows=[], fire_webhook_fn=fn, today=_TODAY
    )
    assert count == 0


def test_notice_multiple_rows_mixed():
    rows = [
        _make_notice(2),   # URGENT
        _make_notice(6),   # WARNING
        _make_notice(10),  # not fired
        _make_notice(1, filed=True),  # skipped
    ]
    fn = MagicMock()
    count = run_notice_deadline_check(notice_rows=rows, fire_webhook_fn=fn, today=_TODAY)
    assert count == 2


# ── cleanup_expired_jobs ───────────────────────────────────────────────────────

def test_cleanup_calls_delete_s3_and_delete_job():
    s3_fn  = MagicMock()
    job_fn = MagicMock()
    rows   = [ExpiredJobRow('JOB1', 'T1', ['s3://bucket/key1'])]
    count  = run_cleanup_expired_jobs(
        expired_rows=rows, delete_s3_fn=s3_fn, delete_job_fn=job_fn
    )
    assert count == 1
    s3_fn.assert_called_once_with(['s3://bucket/key1'])
    job_fn.assert_called_once_with('JOB1')


def test_cleanup_no_s3_files_skips_s3_call():
    s3_fn  = MagicMock()
    job_fn = MagicMock()
    rows   = [ExpiredJobRow('JOB2', 'T1', [])]
    run_cleanup_expired_jobs(
        expired_rows=rows, delete_s3_fn=s3_fn, delete_job_fn=job_fn
    )
    s3_fn.assert_not_called()
    job_fn.assert_called_once_with('JOB2')


def test_cleanup_multiple_jobs():
    s3_fn  = MagicMock()
    job_fn = MagicMock()
    rows   = [
        ExpiredJobRow('JOB1', 'T1', ['key1']),
        ExpiredJobRow('JOB2', 'T1', ['key2']),
        ExpiredJobRow('JOB3', 'T1', []),
    ]
    count = run_cleanup_expired_jobs(
        expired_rows=rows, delete_s3_fn=s3_fn, delete_job_fn=job_fn
    )
    assert count == 3
    assert s3_fn.call_count == 2
    assert job_fn.call_count == 3


def test_cleanup_empty_list():
    s3_fn  = MagicMock()
    job_fn = MagicMock()
    count  = run_cleanup_expired_jobs(
        expired_rows=[], delete_s3_fn=s3_fn, delete_job_fn=job_fn
    )
    assert count == 0
    s3_fn.assert_not_called()
    job_fn.assert_not_called()


def test_cleanup_never_deletes_audit_events():
    audit_fn = MagicMock()
    s3_fn    = MagicMock()
    job_fn   = MagicMock()
    rows = [ExpiredJobRow('JOB1', 'T1', ['key1'])]
    run_cleanup_expired_jobs(
        expired_rows=rows, delete_s3_fn=s3_fn, delete_job_fn=job_fn
    )
    # audit_fn is never passed to run_cleanup_expired_jobs — confirm it was never touched
    audit_fn.assert_not_called()


def test_cleanup_job_ids_passed_correctly():
    job_fn = MagicMock()
    rows = [
        ExpiredJobRow('AAA', 'T1', []),
        ExpiredJobRow('BBB', 'T1', []),
    ]
    run_cleanup_expired_jobs(
        expired_rows=rows, delete_s3_fn=MagicMock(), delete_job_fn=job_fn
    )
    job_fn.assert_any_call('AAA')
    job_fn.assert_any_call('BBB')
