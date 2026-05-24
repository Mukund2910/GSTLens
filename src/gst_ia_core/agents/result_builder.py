from __future__ import annotations

import time
from datetime import datetime, timezone
from decimal import Decimal

from gst_ia_core.models.invoice import MatchResult
from gst_ia_core.models.request import TaskType
from gst_ia_core.models.response import (
    AnalysisResult,
    Confidence,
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
    VendorRiskResult,
)
from gst_ia_core.state import GraphState


def _build_task_result(state: GraphState):  # noqa: ANN201
    task: TaskType = state['task']
    warnings = state.get('parsing_warnings', [])

    if task == TaskType.GSTR2B_RECONCILE:
        return ReconcileResult(
            match_results=state.get('match_results', []),
            matched_count=state.get('matched_count', 0),
            fuzzy_match_count=state.get('fuzzy_match_count', 0),
            probable_match_count=state.get('probable_match_count', 0),
            in_pr_not_2b_count=state.get('in_pr_not_2b_count', 0),
            in_2b_not_pr_count=state.get('in_2b_not_pr_count', 0),
            amount_mismatch_count=state.get('amount_mismatch_count', 0),
            date_mismatch_count=state.get('date_mismatch_count', 0),
            gstin_invalid_count=state.get('gstin_invalid_count', 0),
            duplicate_in_pr_count=state.get('duplicate_in_pr_count', 0),
            total_pr_invoices=state.get('total_pr_invoices', 0),
            total_2b_invoices=state.get('total_2b_invoices', 0),
            itc_safe_inr=state.get('itc_safe_inr', Decimal('0')),
            itc_at_risk_inr=state.get('itc_at_risk_inr', Decimal('0')),
            itc_pending_confirmation_inr=state.get('itc_pending_confirmation_inr', Decimal('0')),
            rcm_liability_inr=state.get('rcm_liability_inr', Decimal('0')),
            vendor_summary=state.get('vendor_summary', []),
            parsing_warnings=warnings,
        )

    if task == TaskType.VENDOR_RISK_SCORE:
        vs = state.get('vendor_summary', [])
        from gst_ia_core.models.vendor import RiskTier
        return VendorRiskResult(
            vendor_scores=[],
            high_risk_count=sum(1 for v in vs if str(v.risk_tier) == 'HIGH'),
            medium_risk_count=sum(1 for v in vs if str(v.risk_tier) == 'MEDIUM'),
            low_risk_count=sum(1 for v in vs if str(v.risk_tier) == 'LOW'),
            periods_analysed=[state.get('period', '')] if state.get('period') else [],
            total_vendors_scored=len(vs),
        )

    if task == TaskType.CASH_FLOW_IMPACT:
        return CashFlowImpactResult(
            itc_at_risk_inr=state.get('itc_at_risk_inr', Decimal('0')),
            itc_safe_inr=state.get('itc_safe_inr', Decimal('0')),
            itc_pending_confirmation_inr=state.get('itc_pending_confirmation_inr', Decimal('0')),
            top_risk_vendors=state.get('vendor_summary', [])[:5],
            match_results=state.get('match_results', []),
            total_invoices=state.get('total_pr_invoices', 0),
        )

    if task == TaskType.NOTICE_RESPONSE_DRAFT:
        notice = state.get('notice_record')
        response_text = state.get('drafted_response', '')
        return NoticeResponseResult(
            notice=notice,
            drafted_response=response_text,
            required_sections=[],
            section_completeness_score=state.get('drafter_section_completeness', Decimal('0')),
            similar_notices_used=0,
            response_word_count=len(response_text.split()),
        )

    if task == TaskType.FILING_CONSISTENCY_CHECK:
        gstr1 = state.get('gstr1_data')
        gstr3b = state.get('gstr3b_data')
        g1_taxable = getattr(gstr1, 'net_taxable_value', Decimal('0')) if gstr1 else Decimal('0')
        g3b_taxable = getattr(gstr3b, 'outward_taxable_value', Decimal('0')) if gstr3b else Decimal('0')
        return FilingConsistencyResult(
            discrepancies=[],
            discrepancy_count=0,
            gstr1_total_taxable=g1_taxable,
            gstr3b_total_taxable=g3b_taxable,
            difference_inr=abs(g1_taxable - g3b_taxable),
            is_consistent=abs(g1_taxable - g3b_taxable) <= Decimal('1'),
        )

    if task == TaskType.PURCHASE_REGISTER_AUDIT:
        return PurchaseRegisterAuditResult(
            issues=[],
            total_invoices=state.get('total_pr_invoices', 0),
            issues_count=state.get('gstin_invalid_count', 0) + state.get('duplicate_in_pr_count', 0),
            invalid_gstin_count=state.get('gstin_invalid_count', 0),
            duplicate_invoice_count=state.get('duplicate_in_pr_count', 0),
            missing_field_count=0,
            source_system_detected='unknown',
        )

    if task == TaskType.MULTI_PERIOD_TREND:
        from gst_ia_core.models.task_results import TrendDirection
        return MultiPeriodTrendResult(
            periods=[state.get('period', '')] if state.get('period') else [],
            period_summaries=[],
            trend_direction=TrendDirection.STABLE,
            avg_match_rate_pct=Decimal('0'),
            total_itc_at_risk_inr=state.get('itc_at_risk_inr', Decimal('0')),
        )

    if task == TaskType.RCM_LIABILITY_CHECK:
        return RCMLiabilityResult(
            rcm_match_results=[],
            total_rcm_liability_inr=state.get('rcm_liability_inr', Decimal('0')),
            rcm_invoice_count=0,
            self_invoiced_count=0,
        )

    if task == TaskType.ISD_DISTRIBUTION_CHECK:
        return ISDDistributionResult(
            isd_entries=[],
            total_isd_credit=Decimal('0'),
            correctly_distributed_count=0,
            incorrectly_distributed_count=0,
            distribution_issues=[],
        )

    raise ValueError(f'Unknown task type: {task}')


def run_result_builder(state: GraphState) -> dict:
    """Final node: assemble AnalysisResult with injected disclaimer. Never LLM-written."""
    # Fast path: validation rejected the request — return the pre-built refusal directly
    if not state.get('validation_passed', True):
        refusal = state.get('refusal_result')
        if refusal is not None:
            return {'final_result': refusal}

    now = datetime.now(timezone.utc)
    started_ms = state.get('started_at_ms', time.perf_counter())
    duration_ms = int((time.perf_counter() - started_ms) * 1000)

    confidence = state.get('confidence_level', Confidence.LOW)
    breakdown = state.get('confidence_breakdown')
    layer1_passed = state.get('layer1_passed', False)
    layer2_score = state.get('layer2_score', Decimal('0'))
    layer3_passed = state.get('layer3_passed', False)
    reviewer_notes = state.get('reviewer_notes')

    requires_ca_review = (
        confidence == Confidence.LOW
        or not layer1_passed
        or not layer3_passed
        or bool(state.get('data_presence_issues'))
    )

    warnings: list[str] = list(state.get('parsing_warnings', []))
    low_confidence_warning = None
    if confidence == Confidence.LOW or requires_ca_review:
        low_confidence_warning = LOW_CONFIDENCE_WARNING
        warnings.append(LOW_CONFIDENCE_WARNING)

    task_result = _build_task_result(state)

    result = AnalysisResult(
        correlation_id=state.get('correlation_id', ''),
        task=state['task'],
        period=state.get('period'),
        summary=state.get('llm_summary', ''),
        confidence_level=confidence,
        confidence_breakdown=breakdown,
        action_items=state.get('action_items', []),
        disclaimer=MANDATORY_DISCLAIMER,           # always injected here, never LLM
        task_result=task_result,
        itc_safe_inr=state.get('itc_safe_inr'),
        itc_at_risk_inr=state.get('itc_at_risk_inr'),
        itc_pending_confirmation_inr=state.get('itc_pending_confirmation_inr'),
        rcm_liability_inr=state.get('rcm_liability_inr'),
        documents_parsed=state.get('documents_parsed', []),
        parsing_warnings=state.get('parsing_warnings', []),
        models_used=state.get('models_used', {}),
        duration_ms=duration_ms,
        started_at=now,
        completed_at=now,
        status='complete',
        warnings=warnings,
        requires_ca_review=requires_ca_review,
        reviewer_notes=reviewer_notes,
        layer1_validation_passed=layer1_passed,
        layer2_consistency_score=layer2_score,
        layer3_review_passed=layer3_passed,
        low_confidence_warning=low_confidence_warning,
    )
    return {'final_result': result}
