from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from gst_ia_core.models.response import (
    AnalysisResult,
    Confidence,
    ConfidenceBreakdown,
    MANDATORY_DISCLAIMER,
)
from gst_ia_core.state import GraphState

_ZERO_BREAKDOWN = ConfidenceBreakdown(
    score=0,
    match_rate_pct=Decimal('0'),
    probable_match_pct=Decimal('0'),
    layer1_passed=False,
    layer2_score=Decimal('0'),
    layer3_passed=False,
    data_presence_issues=[],
    requires_ca_review=True,
)


def run_graceful_failure(state: GraphState) -> dict:
    """Node: critical parser failed — return a partial result, never drop the job."""
    error = state.get('extractor_error', 'Unknown extractor error')
    now = datetime.now(timezone.utc)

    from gst_ia_core.models.task_results import ReconcileResult
    empty_task_result = ReconcileResult(
        match_results=[],
        matched_count=0,
        fuzzy_match_count=0,
        probable_match_count=0,
        in_pr_not_2b_count=0,
        in_2b_not_pr_count=0,
        amount_mismatch_count=0,
        date_mismatch_count=0,
        gstin_invalid_count=0,
        duplicate_in_pr_count=0,
        total_pr_invoices=0,
        total_2b_invoices=0,
        itc_safe_inr=Decimal('0'),
        itc_at_risk_inr=Decimal('0'),
        itc_pending_confirmation_inr=Decimal('0'),
        rcm_liability_inr=Decimal('0'),
        vendor_summary=[],
        parsing_warnings=[error],
    )
    result = AnalysisResult(
        correlation_id=state.get('correlation_id', ''),
        task=state['task'],
        period=state.get('period'),
        summary=f'Analysis could not be completed due to a parsing error: {error}',
        confidence_level=Confidence.LOW,
        confidence_breakdown=_ZERO_BREAKDOWN,
        action_items=['Contact support if this error persists.'],
        disclaimer=MANDATORY_DISCLAIMER,
        task_result=empty_task_result,
        documents_parsed=state.get('documents_parsed', []),
        parsing_warnings=[error],
        models_used={},
        duration_ms=0,
        started_at=now,
        completed_at=now,
        status='failed',
        warnings=[error],
        requires_ca_review=True,
        layer1_validation_passed=False,
        layer2_consistency_score=Decimal('0'),
        layer3_review_passed=False,
    )
    return {'final_result': result}
