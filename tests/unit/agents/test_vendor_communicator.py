"""Unit tests for VendorCommunicator (Phase 10 Addendum)."""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from gst_ia_core.agents.vendor_communicator import (
    VendorCommunicator,
    _compute_relationship,
    _compute_urgency,
    _devanagari_ratio,
    _WHATSAPP_MAX_CHARS,
)
from gst_ia_core.models.invoice import InvoiceRecordRef, MatchResult, MatchStatus
from gst_ia_core.models.vendor import RiskTier, VendorSummary


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_router(response_json: str) -> MagicMock:
    router = MagicMock()
    mock_resp = MagicMock()
    mock_resp.content = response_json
    router.invoke.return_value = mock_resp
    return router


def _make_ref(inv_no: str = 'INV-001', gstin: str = '27AAPFU0939F1ZV',
              amount: Decimal = Decimal('15000.00')) -> InvoiceRecordRef:
    return InvoiceRecordRef(
        raw_source_key='raw:t:j:1',
        vendor_gstin=gstin,
        invoice_number=inv_no,
        invoice_date=date(2024, 3, 15),
        total_value=amount,
    )


def _make_mismatch(inv_no: str = 'INV-001', amount: Decimal = Decimal('15000.00')) -> MatchResult:
    ref = _make_ref(inv_no=inv_no, amount=amount)
    return MatchResult(
        match_status=MatchStatus.IN_PR_NOT_2B,
        pr_ref=ref,
        gstr2b_ref=None,
        itc_at_risk=amount,
        itc_confirmed=Decimal('0'),
        itc_pending_confirmation=Decimal('0'),
        mismatch_fields=[],
        mismatch_details={},
        vendor_name='ACME Corp',
        action_required='Chase vendor',
        requires_human_confirmation=False,
    )


def _make_vendor_summary(risk_tier: RiskTier = RiskTier.LOW,
                          invoice_count: int = 5) -> VendorSummary:
    return VendorSummary(
        vendor_gstin='27AAPFU0939F1ZV',
        vendor_name='ACME Corp',
        invoice_count=invoice_count,
        risk_tier=risk_tier,
        itc_at_risk_inr=Decimal('15000'),
        match_rate_pct=Decimal('80'),
    )


def _valid_en_json(inv_no: str = 'INV-001') -> str:
    return json.dumps({
        'email_subject': 'Missing Invoice in GSTR-2B',
        'email_body': f'Dear Vendor, invoice {inv_no} for ₹15,000.00 is missing from GSTR-2B. Please file.',
        'whatsapp_body': f'Invoice {inv_no} missing from 2B. File now.',
        'tone_used': 'polite',
        'language_used': 'en',
    })


def _valid_hi_json(inv_no: str = 'INV-001') -> str:
    return json.dumps({
        'email_subject': 'GSTR-2B में चालान अनुपस्थित',
        'email_body': (
            f'आपका चालान {inv_no} ₹15,000.00 GSTR-2B में दर्ज नहीं है। '
            'कृपया इसे तुरंत दाखिल करें। आपके सहयोग के लिए धन्यवाद।'
        ),
        'whatsapp_body': f'चालान {inv_no} GSTR-2B में नहीं। दाखिल करें।',
        'tone_used': 'polite',
        'language_used': 'hi',
    })


# ── _compute_relationship ─────────────────────────────────────────────────────

def test_relationship_none_vendor():
    assert _compute_relationship(None) == 'occasional'


def test_relationship_first_time():
    vs = _make_vendor_summary(invoice_count=1)
    assert _compute_relationship(vs) == 'first_time'


def test_relationship_repeat_offender():
    vs = _make_vendor_summary(risk_tier=RiskTier.HIGH, invoice_count=10)
    assert _compute_relationship(vs) == 'repeat_offender'


def test_relationship_occasional():
    vs = _make_vendor_summary(risk_tier=RiskTier.LOW, invoice_count=5)
    assert _compute_relationship(vs) == 'occasional'


# ── _compute_urgency ──────────────────────────────────────────────────────────

def test_urgency_critical():
    assert _compute_urgency(3) == 'critical'
    assert _compute_urgency(1) == 'critical'


def test_urgency_urgent():
    assert _compute_urgency(7) == 'urgent'
    assert _compute_urgency(4) == 'urgent'


def test_urgency_normal():
    assert _compute_urgency(8) == 'normal'
    assert _compute_urgency(30) == 'normal'


# ── _devanagari_ratio ─────────────────────────────────────────────────────────

def test_devanagari_ratio_hindi_text():
    hindi = 'आपका चालान GSTR-2B में दर्ज नहीं है। कृपया दाखिल करें।'
    ratio = _devanagari_ratio(hindi)
    assert ratio >= 0.30


def test_devanagari_ratio_english_text():
    ratio = _devanagari_ratio('Invoice missing from GSTR-2B. Please file.')
    assert ratio == 0.0


def test_devanagari_ratio_empty():
    assert _devanagari_ratio('') == 0.0


# ── generate_message (English) ────────────────────────────────────────────────

def test_english_message_contains_invoice_number():
    router = _make_router(_valid_en_json('INV-001'))
    vc = VendorCommunicator(router)
    msg = vc.generate_message(_make_mismatch('INV-001'), None, deadline_days=10, language='en')
    assert msg is not None
    assert 'INV-001' in msg.email_body
    assert 'INV-001' in msg.whatsapp_body


def test_english_message_amount_in_email_body():
    router = _make_router(_valid_en_json())
    vc = VendorCommunicator(router)
    msg = vc.generate_message(_make_mismatch(amount=Decimal('15000.00')), None,
                               deadline_days=10, language='en')
    assert msg is not None
    assert '15000' in msg.email_body.replace(',', '')


def test_whatsapp_body_under_300_chars():
    router = _make_router(_valid_en_json())
    vc = VendorCommunicator(router)
    msg = vc.generate_message(_make_mismatch(), None, deadline_days=10, language='en')
    assert msg is not None
    assert len(msg.whatsapp_body) < _WHATSAPP_MAX_CHARS


def test_no_forbidden_terms_in_valid_output():
    router = _make_router(_valid_en_json())
    vc = VendorCommunicator(router)
    msg = vc.generate_message(_make_mismatch(), None, deadline_days=10, language='en')
    assert msg is not None
    combined = (msg.email_body + msg.whatsapp_body + msg.email_subject).lower()
    for term in ['gst-ia', 'artificial intelligence', 'automated system']:
        assert term not in combined


# ── generate_message (Hindi) ──────────────────────────────────────────────────

def test_hindi_message_contains_devanagari():
    router = _make_router(_valid_hi_json('INV-001'))
    vc = VendorCommunicator(router)
    msg = vc.generate_message(_make_mismatch('INV-001'), None, deadline_days=5, language='hi')
    assert msg is not None
    combined = msg.email_body + msg.whatsapp_body
    ratio = _devanagari_ratio(combined)
    assert ratio >= 0.30


def test_hindi_message_contains_invoice_number():
    router = _make_router(_valid_hi_json('INV-999'))
    vc = VendorCommunicator(router)
    msg = vc.generate_message(_make_mismatch('INV-999'), None, deadline_days=5, language='hi')
    assert msg is not None
    assert 'INV-999' in msg.email_body
    assert 'INV-999' in msg.whatsapp_body


# ── Validation + retry ────────────────────────────────────────────────────────

def test_forbidden_term_triggers_retry_then_none():
    bad_json = json.dumps({
        'email_subject': 'Notice',
        'email_body': 'Invoice INV-001 ₹15,000.00 processed by automated system.',
        'whatsapp_body': 'INV-001 alert.',
        'tone_used': 'firm',
        'language_used': 'en',
    })
    router = _make_router(bad_json)
    vc = VendorCommunicator(router)
    msg = vc.generate_message(_make_mismatch(), None, deadline_days=10, language='en')
    assert msg is None
    assert router.invoke.call_count == 2  # original + repair retry


def test_whatsapp_too_long_triggers_retry_then_none():
    bad_json = json.dumps({
        'email_subject': 'Subject',
        'email_body': 'Invoice INV-001 for ₹15,000.00 is missing from GSTR-2B.',
        'whatsapp_body': 'X' * 350,
        'tone_used': 'polite',
        'language_used': 'en',
    })
    router = _make_router(bad_json)
    vc = VendorCommunicator(router)
    msg = vc.generate_message(_make_mismatch(), None, deadline_days=10, language='en')
    assert msg is None
    assert router.invoke.call_count == 2


def test_llm_failure_returns_none():
    router = MagicMock()
    router.invoke.side_effect = RuntimeError('LLM down')
    vc = VendorCommunicator(router)
    msg = vc.generate_message(_make_mismatch(), None, deadline_days=10, language='en')
    assert msg is None
