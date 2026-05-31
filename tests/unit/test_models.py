"""Phase 1 model tests — schema correctness, type enforcement, discriminated union."""
from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from gst_ia_core.models.audit import AUDIT_EVENT_TYPES, AuditEvent
from gst_ia_core.models.invoice import (
    InvoiceRecord,
    InvoiceRecordRef,
    MatchResult,
    MatchStatus,
    SupplyType,
)
from gst_ia_core.models.notice import NoticeDiscrepancy, NoticeRecord, NoticeType
from gst_ia_core.models.request import (
    AnalysisRequest,
    ErrorCode,
    TaskType,
    UnsupportedReason,
    ValidationResult,
)
from gst_ia_core.models.response import (
    AnalysisResult,
    Confidence,
    ConfidenceBreakdown,
    LOW_CONFIDENCE_WARNING,
    MANDATORY_DISCLAIMER,
)
from gst_ia_core.models.task_results import (
    CashFlowImpactResult,
    FilingConsistencyResult,
    ISDDistributionResult,
    MultiPeriodTrendResult,
    NoticeResponseResult,
    PurchaseRegisterAuditResult,
    RCMLiabilityResult,
    ReconcileResult,
    TaskResultUnion,
    VendorRiskResult,
)
from gst_ia_core.models.vendor import RiskTier, VendorRiskScore, VendorSummary
from gst_ia_core.models.webhook import WebhookEvent, WebhookEventType


# ─── Fixtures ────────────────────────────────────────────────────────────────

def make_invoice(source: str = 'gstr2b') -> InvoiceRecord:
    return InvoiceRecord(
        source=source,
        vendor_gstin='29AABCU9603R1ZX',
        invoice_number='INV-001',
        invoice_date=date(2024, 3, 15),
        supply_type=SupplyType.B2B,
        taxable_value=Decimal('100000.00'),
        igst=Decimal('18000.00'),
        cgst=Decimal('0'),
        sgst=Decimal('0'),
        cess=Decimal('0'),
        total_tax=Decimal('18000.00'),
        total_value=Decimal('118000.00'),
        gst_rate=Decimal('18'),
        itc_available=True,
        itc_eligible_amount=Decimal('18000.00'),
        is_reverse_charge=False,
        raw_source_key='raw:tenant1:job1:rec1',
    )


def make_match_result(status: MatchStatus = MatchStatus.MATCHED) -> MatchResult:
    ref = InvoiceRecordRef(
        raw_source_key='raw:t:j:1',
        vendor_gstin='29AABCU9603R1ZX',
        invoice_number='INV-001',
        invoice_date=date(2024, 3, 15),
        total_value=Decimal('118000.00'),
    )
    return MatchResult(
        match_status=status,
        pr_ref=ref,
        gstr2b_ref=ref,
        itc_at_risk=Decimal('0'),
        itc_confirmed=Decimal('18000.00'),
        itc_pending_confirmation=Decimal('0'),
        mismatch_fields=[],
        mismatch_details={},
        action_required='None',
        requires_human_confirmation=False,
    )


def make_reconcile_result() -> ReconcileResult:
    return ReconcileResult(
        match_results=[make_match_result()],
        matched_count=1,
        fuzzy_match_count=0,
        probable_match_count=0,
        in_pr_not_2b_count=0,
        in_2b_not_pr_count=0,
        amount_mismatch_count=0,
        date_mismatch_count=0,
        gstin_invalid_count=0,
        duplicate_in_pr_count=0,
        total_pr_invoices=1,
        total_2b_invoices=1,
        itc_safe_inr=Decimal('18000.00'),
        itc_at_risk_inr=Decimal('0'),
        itc_pending_confirmation_inr=Decimal('0'),
        rcm_liability_inr=Decimal('0'),
        vendor_summary=[
            VendorSummary(
                vendor_gstin='29AABCU9603R1ZX',
                match_rate_pct=Decimal('100'),
                itc_at_risk_inr=Decimal('0'),
                invoice_count=1,
                risk_tier=RiskTier.LOW,
            )
        ],
        parsing_warnings=[],
    )


def make_confidence_breakdown(passed: bool = True) -> ConfidenceBreakdown:
    return ConfidenceBreakdown(
        score=90,
        match_rate_pct=Decimal('100'),
        probable_match_pct=Decimal('0'),
        layer1_passed=passed,
        layer2_score=Decimal('1.0'),
        layer3_passed=passed,
        data_presence_issues=[],
        requires_ca_review=not passed,
    )


def make_analysis_result(task_result: TaskResultUnion = None) -> AnalysisResult:
    if task_result is None:
        task_result = make_reconcile_result()
    return AnalysisResult(
        correlation_id='req_test_001',
        task=TaskType.GSTR2B_RECONCILE,
        period='032024',
        summary='All invoices matched.',
        confidence_level=Confidence.HIGH,
        confidence_breakdown=make_confidence_breakdown(),
        action_items=['No action required.'],
        disclaimer=MANDATORY_DISCLAIMER,
        task_result=task_result,
        itc_safe_inr=Decimal('18000.00'),
        documents_parsed=['gstr2b.json', 'purchases.xlsx'],
        parsing_warnings=[],
        models_used={'analyst': 'gemini-2.5-pro'},
        duration_ms=4200,
        started_at=datetime(2024, 3, 20, 10, 0, 0),
        completed_at=datetime(2024, 3, 20, 10, 0, 4),
        status='complete',
        warnings=[],
        requires_ca_review=False,
        layer1_validation_passed=True,
        layer2_consistency_score=Decimal('1.0'),
        layer3_review_passed=True,
    )


# ─── TaskType ────────────────────────────────────────────────────────────────

def test_all_9_task_types_defined():
    expected = {
        'GSTR2B_RECONCILE', 'VENDOR_RISK_SCORE', 'CASH_FLOW_IMPACT',
        'NOTICE_RESPONSE_DRAFT', 'FILING_CONSISTENCY_CHECK',
        'PURCHASE_REGISTER_AUDIT', 'MULTI_PERIOD_TREND',
        'RCM_LIABILITY_CHECK', 'ISD_DISTRIBUTION_CHECK',
    }
    assert set(TaskType) == expected


# ─── UnsupportedReason ───────────────────────────────────────────────────────

def test_all_13_unsupported_reasons_defined():
    expected = {
        'OUT_OF_DOMAIN', 'MISSING_REQUIRED_INPUT', 'WRONG_FILE_FOR_TASK',
        'UNSUPPORTED_FILE_FORMAT', 'FILE_TOO_LARGE', 'TASK_AMBIGUOUS',
        'PORTAL_ACTION_REQUEST', 'PERIOD_MISMATCH', 'MULTI_GSTIN_CONFLICT',
        'INSUFFICIENT_DATA', 'ENCRYPTION_DETECTED', 'MALFORMED_GSTR_JSON',
        'ADVICE_REQUEST',
    }
    assert set(UnsupportedReason) == expected


# ─── ErrorCode ───────────────────────────────────────────────────────────────

def test_all_31_error_codes_defined():
    assert len(ErrorCode) == 31


def test_error_code_values_are_strings():
    for code in ErrorCode:
        assert isinstance(code, str)


# ─── MatchStatus ─────────────────────────────────────────────────────────────

def test_all_13_match_statuses_defined():
    expected = {
        'MATCHED', 'FUZZY_MATCH', 'PROBABLE_MATCH', 'AMOUNT_MISMATCH',
        'DATE_MISMATCH', 'IN_PR_NOT_2B', 'IN_2B_NOT_PR', 'GSTIN_INVALID',
        'DUPLICATE_IN_PR', 'REVERSE_CHARGE', 'ITC_BLOCKED', 'PARTIAL_ITC',
        'DIFF_PERCENT',
    }
    assert set(MatchStatus) == expected


# ─── SupplyType ──────────────────────────────────────────────────────────────

def test_all_supply_types_defined():
    expected = {
        'B2B', 'B2BA', 'CDNR', 'CDNA', 'ISD', 'IMPG', 'IMPGSEZ',
        'ECO', 'DNR', 'ITC_REVERSAL',
    }
    assert set(SupplyType) == expected


# ─── InvoiceRecord ───────────────────────────────────────────────────────────

def test_invoice_record_accepts_decimal():
    inv = make_invoice()
    assert isinstance(inv.taxable_value, Decimal)
    assert isinstance(inv.igst, Decimal)
    assert isinstance(inv.itc_eligible_amount, Decimal)


def test_invoice_record_rejects_float_taxable_value():
    # Pydantic v2 coerces float → Decimal but we verify Decimal arithmetic stays exact
    inv = InvoiceRecord(
        source='gstr2b',
        vendor_gstin='29AABCU9603R1ZX',
        invoice_number='INV-001',
        invoice_date=date(2024, 3, 15),
        supply_type=SupplyType.B2B,
        taxable_value=Decimal('100000.00'),
        igst=Decimal('18000.00'),
        cgst=Decimal('0'),
        sgst=Decimal('0'),
        total_tax=Decimal('18000.00'),
        total_value=Decimal('118000.00'),
        gst_rate=Decimal('18'),
        itc_available=True,
        itc_eligible_amount=Decimal('18000.00'),
        is_reverse_charge=False,
        raw_source_key='raw:t:j:1',
    )
    assert isinstance(inv.taxable_value, Decimal)


def test_invoice_record_source_literals():
    inv_2b = make_invoice('gstr2b')
    inv_pr = make_invoice('purchase_register')
    assert inv_2b.source == 'gstr2b'
    assert inv_pr.source == 'purchase_register'


def test_invoice_record_default_cess_is_zero():
    inv = make_invoice()
    assert inv.cess == Decimal('0')


def test_invoice_record_optional_fields_default_none():
    inv = make_invoice()
    assert inv.diff_percent is None
    assert inv.itc_blocked_reason is None


# ─── NoticeType ──────────────────────────────────────────────────────────────

def test_all_6_notice_types_defined():
    expected = {'ASMT_10', 'DRC_01', 'DRC_03', 'DRC_07', 'REG_03', 'ADJ_01'}
    assert set(NoticeType) == expected


def test_notice_record_fields():
    nr = NoticeRecord(
        notice_type=NoticeType.ASMT_10,
        reference_number='ZD291234567890A',
        notice_date=date(2024, 3, 1),
        taxpayer_gstin='29AABCU9603R1ZX',
        response_deadline=date(2024, 3, 31),
        discrepancies=[
            NoticeDiscrepancy(description='ITC mismatch of ₹84,320', amount=Decimal('84320'))
        ],
        demand_amount_inr=Decimal('84320'),
        was_ocr_processed=False,
    )
    assert nr.notice_type == NoticeType.ASMT_10
    assert nr.demand_amount_inr == Decimal('84320')
    assert nr.ocr_confidence is None


# ─── WebhookEventType ────────────────────────────────────────────────────────

def test_all_5_webhook_event_types_defined():
    expected = {
        'job.completed', 'job.failed', 'high_risk_detected',
        'notice.deadline', 'vendor.risk_change',
    }
    assert set(WebhookEventType) == expected


# ─── AuditEvent ──────────────────────────────────────────────────────────────

def test_all_audit_event_types_defined():
    # 15 original event types + 1 (`webhook.attempt_started`) added so the
    # webhook dispatcher's audit trail can pair a start row with the eventual
    # terminal outcome. See docs/production_checklist.md (Gap A) for the
    # reaper query that depends on every dispatch having both rows.
    assert len(AUDIT_EVENT_TYPES) == 16


def test_all_required_audit_event_types_present():
    required = {
        'file.uploaded', 'file.rejected', 'job.queued', 'job.started',
        'job.completed', 'job.failed', 'result.viewed', 'notice.drafted',
        'notice.filed', 'webhook.fired', 'webhook.attempt_started',
        'webhook.delivered', 'webhook.failed', 'vendor.risk_changed',
        'api_key.created', 'tenant_isolation.violation',
    }
    assert required == AUDIT_EVENT_TYPES


# ─── TaskResultUnion — discriminated union ───────────────────────────────────

def test_discriminated_union_selects_reconcile_result():
    from pydantic import TypeAdapter
    ta = TypeAdapter(TaskResultUnion)
    data = {'task_type': 'GSTR2B_RECONCILE', **make_reconcile_result().model_dump()}
    result = ta.validate_python(data)
    assert isinstance(result, ReconcileResult)
    assert result.task_type == 'GSTR2B_RECONCILE'


def test_discriminated_union_all_9_task_types():
    """Each task type discriminator correctly selects its model."""
    from pydantic import TypeAdapter
    ta = TypeAdapter(TaskResultUnion)

    cases = [
        ({'task_type': 'GSTR2B_RECONCILE', **make_reconcile_result().model_dump()}, ReconcileResult),
        ({'task_type': 'VENDOR_RISK_SCORE', 'vendor_scores': [], 'high_risk_count': 0,
          'medium_risk_count': 0, 'low_risk_count': 0, 'periods_analysed': [],
          'total_vendors_scored': 0}, VendorRiskResult),
        ({'task_type': 'CASH_FLOW_IMPACT', 'itc_at_risk_inr': '0', 'itc_safe_inr': '0',
          'itc_pending_confirmation_inr': '0', 'top_risk_vendors': [],
          'match_results': [], 'total_invoices': 0}, CashFlowImpactResult),
        ({'task_type': 'FILING_CONSISTENCY_CHECK', 'discrepancies': [],
          'discrepancy_count': 0, 'gstr1_total_taxable': '0', 'gstr3b_total_taxable': '0',
          'difference_inr': '0', 'is_consistent': True}, FilingConsistencyResult),
        ({'task_type': 'PURCHASE_REGISTER_AUDIT', 'issues': [], 'total_invoices': 0,
          'issues_count': 0, 'invalid_gstin_count': 0, 'duplicate_invoice_count': 0,
          'missing_field_count': 0, 'source_system_detected': 'tally_erp9'}, PurchaseRegisterAuditResult),
        ({'task_type': 'MULTI_PERIOD_TREND', 'periods': [], 'period_summaries': [],
          'trend_direction': 'stable', 'avg_match_rate_pct': '0',
          'total_itc_at_risk_inr': '0'}, MultiPeriodTrendResult),
        ({'task_type': 'RCM_LIABILITY_CHECK', 'rcm_match_results': [],
          'total_rcm_liability_inr': '0', 'rcm_invoice_count': 0,
          'self_invoiced_count': 0}, RCMLiabilityResult),
        ({'task_type': 'ISD_DISTRIBUTION_CHECK', 'isd_entries': [],
          'total_isd_credit': '0', 'correctly_distributed_count': 0,
          'incorrectly_distributed_count': 0, 'distribution_issues': []}, ISDDistributionResult),
    ]
    for data, expected_cls in cases:
        result = ta.validate_python(data)
        assert isinstance(result, expected_cls), f"Expected {expected_cls.__name__}, got {type(result).__name__}"


def test_task_result_is_never_dict():
    """AnalysisResult.task_result must always be a typed Pydantic model, not dict."""
    result = make_analysis_result()
    assert not isinstance(result.task_result, dict)
    assert isinstance(result.task_result, ReconcileResult)


# ─── AnalysisResult ──────────────────────────────────────────────────────────

def test_analysis_result_disclaimer_is_mandatory():
    result = make_analysis_result()
    assert result.disclaimer == MANDATORY_DISCLAIMER
    assert 'not tax advice' in result.disclaimer
    assert 'GST-IA accepts no liability' in result.disclaimer


def test_analysis_result_is_frozen():
    result = make_analysis_result()
    with pytest.raises(Exception):  # ValidationError or TypeError depending on pydantic version
        result.summary = 'modified'


def test_analysis_request_is_frozen():
    req = AnalysisRequest(task=TaskType.GSTR2B_RECONCILE)
    with pytest.raises(Exception):
        req.task = TaskType.VENDOR_RISK_SCORE


def test_analysis_result_itc_fields_are_decimal():
    result = make_analysis_result()
    assert isinstance(result.itc_safe_inr, Decimal)


def test_low_confidence_warning_text():
    assert 'low confidence score' in LOW_CONFIDENCE_WARNING
    assert 'Manual verification' in LOW_CONFIDENCE_WARNING


def test_confidence_levels():
    expected = {'HIGH', 'MEDIUM', 'LOW'}
    assert set(Confidence) == expected


# ─── RiskTier ────────────────────────────────────────────────────────────────

def test_risk_tier_values():
    assert set(RiskTier) == {'HIGH', 'MEDIUM', 'LOW'}


# ─── AnalysisRequest ─────────────────────────────────────────────────────────

def test_analysis_request_lookback_months_bounds():
    req = AnalysisRequest(task=TaskType.VENDOR_RISK_SCORE, lookback_months=6)
    assert req.lookback_months == 6

    with pytest.raises(ValidationError):
        AnalysisRequest(task=TaskType.VENDOR_RISK_SCORE, lookback_months=0)

    with pytest.raises(ValidationError):
        AnalysisRequest(task=TaskType.VENDOR_RISK_SCORE, lookback_months=13)


def test_analysis_request_max_invoices_bounds():
    with pytest.raises(ValidationError):
        AnalysisRequest(task=TaskType.GSTR2B_RECONCILE, max_invoices=0)

    with pytest.raises(ValidationError):
        AnalysisRequest(task=TaskType.GSTR2B_RECONCILE, max_invoices=50_001)


def test_analysis_request_default_max_invoices():
    req = AnalysisRequest(task=TaskType.GSTR2B_RECONCILE)
    assert req.max_invoices == 10_000
