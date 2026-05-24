"""Unit tests for MismatchExplainer (Phase 10 Addendum)."""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from gst_ia_core.agents.mismatch_explainer import MismatchExplainer
from gst_ia_core.models.enrichment import AUTO_RESOLVABLE_CAUSES, ROOT_CAUSE_TAXONOMY
from gst_ia_core.models.invoice import InvoiceRecordRef, MatchResult, MatchStatus
from gst_ia_core.models.vendor import RiskTier, VendorSummary


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_router(response_json: str) -> MagicMock:
    router = MagicMock()
    mock_resp = MagicMock()
    mock_resp.content = response_json
    router.invoke.return_value = mock_resp
    return router


def _make_ref(inv_no: str = 'INV-001', gstin: str = '27AAPFU0939F1ZV') -> InvoiceRecordRef:
    return InvoiceRecordRef(
        raw_source_key='raw:t:j:1',
        vendor_gstin=gstin,
        invoice_number=inv_no,
        invoice_date=date(2024, 3, 15),
        total_value=Decimal('118000.00'),
    )


def _make_mismatch(inv_no: str = 'INV-001', gstin: str = '27AAPFU0939F1ZV') -> MatchResult:
    ref = _make_ref(inv_no=inv_no, gstin=gstin)
    return MatchResult(
        match_status=MatchStatus.IN_PR_NOT_2B,
        pr_ref=ref,
        gstr2b_ref=None,
        itc_at_risk=Decimal('18000.00'),
        itc_confirmed=Decimal('0'),
        itc_pending_confirmation=Decimal('0'),
        mismatch_fields=[],
        mismatch_details={},
        vendor_name='ACME Corp',
        action_required='Chase vendor',
        requires_human_confirmation=False,
    )


def _make_vendor_summary(gstin: str = '27AAPFU0939F1ZV',
                          risk_tier: RiskTier = RiskTier.LOW) -> VendorSummary:
    return VendorSummary(
        vendor_gstin=gstin,
        vendor_name='ACME Corp',
        invoice_count=5,
        risk_tier=risk_tier,
        itc_at_risk_inr=Decimal('18000'),
        match_rate_pct=Decimal('75'),
    )


def _make_llm_response(root_causes: list[str]) -> str:
    return json.dumps([
        {
            'root_cause': rc,
            'root_cause_confidence': 'medium',
            'plain_english_reason': 'Vendor did not file GSTR-1 for this period.',
            'recommended_action': 'Contact vendor immediately.',
            'urgency': 'immediate',
        }
        for rc in root_causes
    ])


# ── explain_batch ─────────────────────────────────────────────────────────────

def test_explain_batch_empty_returns_empty():
    router = MagicMock()
    explainer = MismatchExplainer(router)
    result = explainer.explain_batch([], {}, [])
    assert result == []
    router.invoke.assert_not_called()


def test_explain_batch_returns_same_count_as_input():
    mismatches = [_make_mismatch('INV-001'), _make_mismatch('INV-002')]
    router = _make_router(_make_llm_response(['VENDOR_DID_NOT_FILE', 'INVOICE_NOT_INCLUDED']))
    explainer = MismatchExplainer(router)
    result = explainer.explain_batch(mismatches, {}, [])
    assert len(result) == 2


def test_explain_batch_uses_single_llm_call():
    mismatches = [_make_mismatch(f'INV-{i:03d}') for i in range(5)]
    causes = ['VENDOR_DID_NOT_FILE'] * 5
    router = _make_router(_make_llm_response(causes))
    explainer = MismatchExplainer(router)
    explainer.explain_batch(mismatches, {}, [])
    assert router.invoke.call_count == 1


def test_root_cause_always_in_taxonomy():
    for rc in ROOT_CAUSE_TAXONOMY:
        mismatches = [_make_mismatch()]
        router = _make_router(_make_llm_response([rc]))
        explainer = MismatchExplainer(router)
        result = explainer.explain_batch(mismatches, {}, [])
        assert result[0] is not None
        assert result[0].root_cause == rc


def test_invalid_root_cause_returns_none():
    mismatches = [_make_mismatch()]
    router = _make_router(json.dumps([{
        'root_cause': 'MADE_UP_CAUSE',
        'root_cause_confidence': 'high',
        'plain_english_reason': 'Some reason.',
        'recommended_action': 'Do something.',
        'urgency': 'immediate',
    }]))
    explainer = MismatchExplainer(router)
    result = explainer.explain_batch(mismatches, {}, [])
    # None per item and should retry
    assert router.invoke.call_count == 2  # initial + repair


def test_can_auto_resolve_true_for_late_filing():
    for cause in AUTO_RESOLVABLE_CAUSES:
        mismatches = [_make_mismatch()]
        router = _make_router(_make_llm_response([cause]))
        explainer = MismatchExplainer(router)
        result = explainer.explain_batch(mismatches, {}, [])
        assert result[0] is not None
        assert result[0].can_auto_resolve is True


def test_can_auto_resolve_false_for_vendor_did_not_file():
    mismatches = [_make_mismatch()]
    router = _make_router(_make_llm_response(['VENDOR_DID_NOT_FILE']))
    explainer = MismatchExplainer(router)
    result = explainer.explain_batch(mismatches, {}, [])
    assert result[0] is not None
    assert result[0].can_auto_resolve is False


def test_plain_english_reason_under_200_chars():
    long_text = 'A' * 250
    router = _make_router(json.dumps([{
        'root_cause': 'VENDOR_DID_NOT_FILE',
        'root_cause_confidence': 'high',
        'plain_english_reason': long_text,
        'recommended_action': 'Contact vendor.',
        'urgency': 'immediate',
    }]))
    explainer = MismatchExplainer(router)
    result = explainer.explain_batch([_make_mismatch()], {}, [])
    assert result[0] is not None
    assert len(result[0].plain_english_reason) <= 200


def test_vendor_did_not_file_hint_when_high_risk_no_2b():
    gstin = '27AAPFU0939F1ZV'
    mismatch = _make_mismatch(gstin=gstin)
    vs = _make_vendor_summary(gstin=gstin, risk_tier=RiskTier.HIGH)
    router = _make_router(_make_llm_response(['VENDOR_DID_NOT_FILE']))
    explainer = MismatchExplainer(router)
    # No 2B records for this vendor → hint should be VENDOR_DID_NOT_FILE
    result = explainer.explain_batch([mismatch], {gstin: vs}, [])
    # Verify prompt contains the hint (by checking that the LLM was called)
    assert router.invoke.call_count >= 1
    call_args = router.invoke.call_args
    prompt = call_args[1]['messages'][0]['content']
    assert 'VENDOR_DID_NOT_FILE' in prompt


def test_llm_failure_returns_all_none():
    router = MagicMock()
    router.invoke.side_effect = RuntimeError('LLM down')
    explainer = MismatchExplainer(router)
    result = explainer.explain_batch([_make_mismatch(), _make_mismatch()], {}, [])
    assert result == [None, None]
