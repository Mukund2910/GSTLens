"""Unit tests for enrichment models (Phase 10 Addendum)."""
from __future__ import annotations

from decimal import Decimal

import pytest

from gst_ia_core.models.enrichment import (
    AUTO_RESOLVABLE_CAUSES,
    CONTESTABLE_CODES,
    ITC_DISCLAIMER,
    PERMANENTLY_BLOCKED_CODES,
    REASON_CODE_LOOKUP,
    ROOT_CAUSE_TAXONOMY,
    VALID_RECOVERY_CHANCES,
    ITCBlockExplanation,
    ITCBlockSummaryItem,
    MismatchExplanation,
    VendorMessage,
)


def test_vendor_message_fields():
    msg = VendorMessage(
        email_subject='Test subject',
        email_body='Body with INV-001 and ₹1,000.00',
        whatsapp_body='Short WA message INV-001',
        tone_used='polite',
        language_used='en',
    )
    assert msg.email_subject == 'Test subject'
    assert msg.tone_used == 'polite'
    assert msg.language_used == 'en'


def test_mismatch_explanation_auto_resolve_true():
    for cause in AUTO_RESOLVABLE_CAUSES:
        expl = MismatchExplanation(
            root_cause=cause,
            root_cause_confidence='high',
            plain_english_reason='Vendor filed late.',
            recommended_action='Wait for next period.',
            urgency='this_week',
            can_auto_resolve=True,
        )
        assert expl.can_auto_resolve is True


def test_root_cause_taxonomy_size():
    assert len(ROOT_CAUSE_TAXONOMY) == 8


def test_itc_disclaimer_is_hardcoded():
    assert 'qualified CA' in ITC_DISCLAIMER
    assert 'not tax advice' in ITC_DISCLAIMER


def test_itc_block_explanation_defaults_disclaimer():
    expl = ITCBlockExplanation(
        reason_plain_english='Blocked under Section 17(5)(b).',
        is_permanent_block=True,
        is_contestable=False,
        resolution_path='No resolution — permanently blocked.',
        estimated_recovery_chance='none',
    )
    assert expl.disclaimer == ITC_DISCLAIMER


def test_permanently_blocked_codes_not_contestable():
    overlap = PERMANENTLY_BLOCKED_CODES & CONTESTABLE_CODES
    assert len(overlap) == 0


def test_valid_recovery_chances():
    assert VALID_RECOVERY_CHANCES == {'high', 'medium', 'low', 'none'}


def test_itc_block_summary_item():
    expl = ITCBlockExplanation(
        reason_plain_english='Blocked.',
        is_permanent_block=True,
        is_contestable=False,
        resolution_path='No path.',
        estimated_recovery_chance='none',
    )
    item = ITCBlockSummaryItem(
        vendor_name='ACME Corp',
        invoice_number='INV-001',
        amount_blocked=Decimal('5000.00'),
        explanation=expl,
    )
    assert item.amount_blocked == Decimal('5000.00')
    assert item.vendor_name == 'ACME Corp'
