from __future__ import annotations

import time
from datetime import datetime, timezone
from decimal import Decimal

from gst_ia_core.models.response import (
    AnalysisResult,
    Confidence,
    ConfidenceBreakdown,
    MANDATORY_DISCLAIMER,
)
from gst_ia_core.models.task_results import ReconcileResult
from gst_ia_core.state import GraphState
from gst_ia_core.validation.input_validator import InputValidator, ValidatorInput

_EMPTY_TASK_RESULT = ReconcileResult(
    match_results=[], matched_count=0, fuzzy_match_count=0, probable_match_count=0,
    in_pr_not_2b_count=0, in_2b_not_pr_count=0, amount_mismatch_count=0,
    date_mismatch_count=0, gstin_invalid_count=0, duplicate_in_pr_count=0,
    total_pr_invoices=0, total_2b_invoices=0,
    itc_safe_inr=Decimal('0'), itc_at_risk_inr=Decimal('0'),
    itc_pending_confirmation_inr=Decimal('0'), rcm_liability_inr=Decimal('0'),
    vendor_summary=[], parsing_warnings=[],
)


_validator = InputValidator()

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


def run_input_validator(state: GraphState) -> dict:
    """Node 1: validate request; on failure return a refusal AnalysisResult."""
    inp = ValidatorInput(
        task=state.get('task'),
        gstr2b_path=state.get('gstr2b_path'),
        purchase_register_path=state.get('purchase_register_path'),
        gstr1_path=state.get('gstr1_path'),
        gstr3b_path=state.get('gstr3b_path'),
        notice_path=state.get('notice_path'),
        period=state.get('period'),
        query_text=state.get('query_text', ''),
    )
    result = _validator.validate(inp)

    if result.is_valid:
        return {'validation_passed': True}

    task = state.get('task') or 'GSTR2B_RECONCILE'
    now = datetime.now(timezone.utc)
    refusal = AnalysisResult(
        correlation_id=state.get('correlation_id', ''),
        task=task,  # type: ignore[arg-type]
        period=state.get('period'),
        summary=f'Request rejected: {result.error_message}',
        confidence_level=Confidence.LOW,
        confidence_breakdown=_ZERO_BREAKDOWN,
        action_items=['Please correct the input and resubmit.'],
        disclaimer=MANDATORY_DISCLAIMER,
        task_result=_EMPTY_TASK_RESULT,
        documents_parsed=[],
        parsing_warnings=[],
        models_used={},
        duration_ms=0,
        started_at=now,
        completed_at=now,
        status='failed',
        warnings=[result.error_message or ''],
        requires_ca_review=True,
        layer1_validation_passed=False,
        layer2_consistency_score=Decimal('0'),
        layer3_review_passed=False,
    )
    return {
        'validation_passed': False,
        'validation_error_code': str(result.error_code),
        'validation_error_message': result.error_message,
        'refusal_result': refusal,
    }
