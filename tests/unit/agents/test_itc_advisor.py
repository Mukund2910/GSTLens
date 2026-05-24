"""Unit tests for ITCAdvisor (Phase 10 Addendum)."""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from gst_ia_core.agents.itc_advisor import ITCAdvisor
from gst_ia_core.models.enrichment import (
    CONTESTABLE_CODES,
    ITC_DISCLAIMER,
    PERMANENTLY_BLOCKED_CODES,
    VALID_RECOVERY_CHANCES,
)
from gst_ia_core.models.invoice import (
    InvoiceRecord,
    InvoiceRecordRef,
    MatchResult,
    MatchStatus,
    SupplyType,
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_router(response_json: str) -> MagicMock:
    router = MagicMock()
    mock_resp = MagicMock()
    mock_resp.content = response_json
    router.invoke.return_value = mock_resp
    return router


def _make_invoice_record(inv_no: str = 'INV-001', igst: Decimal = Decimal('18000'),
                          total_tax: Decimal = Decimal('18000'),
                          block_reason: str = 'Section 17(5)(b)') -> InvoiceRecord:
    return InvoiceRecord(
        source='gstr2b',
        vendor_gstin='27AAPFU0939F1ZV',
        invoice_number=inv_no,
        invoice_date=date(2024, 3, 15),
        supply_type=SupplyType.B2B,
        taxable_value=Decimal('100000.00'),
        igst=igst,
        cgst=Decimal('0'),
        sgst=Decimal('0'),
        total_tax=total_tax,
        total_value=Decimal('118000.00'),
        gst_rate=Decimal('18'),
        itc_available=False,
        itc_eligible_amount=Decimal('0'),
        is_reverse_charge=False,
        itc_blocked_reason=block_reason,
        raw_source_key='raw:t:j:1',
    )


def _make_ref(inv_no: str = 'INV-001') -> InvoiceRecordRef:
    return InvoiceRecordRef(
        raw_source_key='raw:t:j:1',
        vendor_gstin='27AAPFU0939F1ZV',
        invoice_number=inv_no,
        invoice_date=date(2024, 3, 15),
        total_value=Decimal('118000.00'),
    )


def _make_blocked_match(inv_no: str = 'INV-001', status: MatchStatus = MatchStatus.ITC_BLOCKED,
                         block_reason: str = 'Section 17(5)(b)') -> MatchResult:
    ref = _make_ref(inv_no)
    return MatchResult(
        match_status=status,
        pr_ref=None,
        gstr2b_ref=ref,
        itc_at_risk=Decimal('18000.00'),
        itc_confirmed=Decimal('0'),
        itc_pending_confirmation=Decimal('0'),
        mismatch_fields=[],
        mismatch_details={'itc_blocked_reason': block_reason, 'elgblitc': 'Blocked'},
        vendor_name='ACME Corp',
        action_required='Do not claim ITC',
        requires_human_confirmation=False,
    )


def _make_llm_response(count: int = 1, recovery: str = 'none') -> str:
    return json.dumps([
        {
            'reason_plain_english': 'ITC is permanently blocked under this section.',
            'resolution_path': 'No resolution available — permanently blocked.',
            'business_type_note': None,
            'estimated_recovery_chance': recovery,
        }
        for _ in range(count)
    ])


# ── explain_from_match_results ────────────────────────────────────────────────

def test_no_blocked_invoices_returns_empty():
    matched = MatchResult(
        match_status=MatchStatus.MATCHED,
        pr_ref=_make_ref(),
        gstr2b_ref=_make_ref(),
        itc_at_risk=Decimal('0'),
        itc_confirmed=Decimal('18000'),
        itc_pending_confirmation=Decimal('0'),
        mismatch_fields=[],
        mismatch_details={},
        action_required='None',
        requires_human_confirmation=False,
    )
    router = MagicMock()
    advisor = ITCAdvisor(router)
    result = advisor.explain_from_match_results([matched], [])
    assert result == []
    router.invoke.assert_not_called()


def test_section_17_5_b_is_permanently_blocked():
    match = _make_blocked_match(block_reason='Section 17(5)(b)')
    rec = _make_invoice_record(block_reason='Section 17(5)(b)')
    router = _make_router(_make_llm_response(1, 'none'))
    advisor = ITCAdvisor(router)
    result = advisor.explain_from_match_results([match], [rec])
    assert len(result) == 1
    assert result[0].explanation.is_permanent_block is True


def test_rule_86a_is_contestable():
    match = _make_blocked_match(block_reason='Rule 86A')
    rec = _make_invoice_record(block_reason='Rule 86A')
    router = _make_router(_make_llm_response(1, 'medium'))
    advisor = ITCAdvisor(router)
    result = advisor.explain_from_match_results([match], [rec])
    assert len(result) == 1
    assert result[0].explanation.is_contestable is True


def test_disclaimer_always_hardcoded():
    match = _make_blocked_match(block_reason='Section 17(5)(h)')
    router = _make_router(_make_llm_response(1))
    advisor = ITCAdvisor(router)
    result = advisor.explain_from_match_results([match], [])
    assert len(result) == 1
    assert result[0].explanation.disclaimer == ITC_DISCLAIMER
    assert 'qualified CA' in result[0].explanation.disclaimer


def test_igst20_claimable_computed_by_code():
    igst = Decimal('18000')
    match = _make_blocked_match(block_reason='IGST20', status=MatchStatus.PARTIAL_ITC)
    match = match.model_copy(update={'mismatch_details': {'itc_blocked_reason': 'IGST20', 'elgblitc': 'IGST20'}})
    rec = _make_invoice_record(inv_no='INV-001', igst=igst, block_reason='IGST20')
    router = _make_router(_make_llm_response(1, 'medium'))
    advisor = ITCAdvisor(router)
    # Verify claimable computed in _build_batch_items: igst * 0.20
    items = advisor._build_batch_items([match], {'INV-001': rec}, None)
    expected = str(igst * Decimal('0.20'))
    assert items[0]['claimable_amount'] == expected


def test_itc50_claimable_computed_by_code():
    total_tax = Decimal('18000')
    match = _make_blocked_match(block_reason='ITC50', status=MatchStatus.PARTIAL_ITC)
    match = match.model_copy(update={'mismatch_details': {'itc_blocked_reason': 'ITC50', 'elgblitc': 'ITC50'}})
    rec = _make_invoice_record(inv_no='INV-001', total_tax=total_tax, block_reason='ITC50')
    router = _make_router(_make_llm_response(1, 'low'))
    advisor = ITCAdvisor(router)
    items = advisor._build_batch_items([match], {'INV-001': rec}, None)
    expected = str(total_tax * Decimal('0.50'))
    assert items[0]['claimable_amount'] == expected


def test_all_permanently_blocked_codes_are_permanent():
    for code in PERMANENTLY_BLOCKED_CODES:
        match = _make_blocked_match(block_reason=code)
        router = _make_router(_make_llm_response(1))
        advisor = ITCAdvisor(router)
        result = advisor.explain_from_match_results([match], [])
        assert len(result) == 1, f'Expected result for code {code}'
        assert result[0].explanation.is_permanent_block is True, f'Expected permanent for {code}'


def test_all_contestable_codes_are_contestable():
    for code in CONTESTABLE_CODES:
        match = _make_blocked_match(block_reason=code)
        router = _make_router(_make_llm_response(1))
        advisor = ITCAdvisor(router)
        result = advisor.explain_from_match_results([match], [])
        assert len(result) == 1
        assert result[0].explanation.is_contestable is True, f'Expected contestable for {code}'


def test_estimated_recovery_chance_valid():
    match = _make_blocked_match()
    router = _make_router(_make_llm_response(1, 'high'))
    advisor = ITCAdvisor(router)
    result = advisor.explain_from_match_results([match], [])
    assert result[0].explanation.estimated_recovery_chance in VALID_RECOVERY_CHANCES


def test_invalid_recovery_chance_defaults_to_low():
    match = _make_blocked_match()
    bad_response = json.dumps([{
        'reason_plain_english': 'Blocked.',
        'resolution_path': 'No path.',
        'business_type_note': None,
        'estimated_recovery_chance': 'impossible',  # invalid
    }])
    router = _make_router(bad_response)
    advisor = ITCAdvisor(router)
    result = advisor.explain_from_match_results([match], [])
    assert result[0].explanation.estimated_recovery_chance == 'low'


def test_batch_returns_same_count_as_blocked():
    matches = [_make_blocked_match(f'INV-{i:03d}') for i in range(3)]
    router = _make_router(_make_llm_response(3))
    advisor = ITCAdvisor(router)
    result = advisor.explain_from_match_results(matches, [])
    assert len(result) == 3


def test_uses_single_llm_call_for_batch():
    matches = [_make_blocked_match(f'INV-{i:03d}') for i in range(4)]
    router = _make_router(_make_llm_response(4))
    advisor = ITCAdvisor(router)
    advisor.explain_from_match_results(matches, [])
    assert router.invoke.call_count == 1


def test_llm_failure_returns_empty():
    router = MagicMock()
    router.invoke.side_effect = RuntimeError('LLM down')
    advisor = ITCAdvisor(router)
    match = _make_blocked_match()
    result = advisor.explain_from_match_results([match], [])
    assert result == []
