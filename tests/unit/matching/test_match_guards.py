"""Tests for the four match-guard helpers:
  - classify_period_mismatch
  - amount_collision_risk
  - detect_decimal_shift
  - check_invoice_number_collision

Also covers Failure Modes:
  - "Pentagon 10× decimal shift → detect_decimal_shift catches it"
  - "Invoice '5' collision → check_invoice_number_collision prevents wrong match"
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

import pytest

from gst_ia_core.matching.match_guards import (
    amount_collision_risk,
    check_invoice_number_collision,
    classify_period_mismatch,
    detect_decimal_shift,
)
from gst_ia_core.matching.normaliser import normalise_invoice_number
from gst_ia_core.models.invoice import InvoiceRecord, SupplyType


def _r(
    gstin: str = '29AAAAC0000A1ZW',
    inv: str = 'INV001',
    inv_date: date = date(2024, 3, 1),
    total_value: Decimal = Decimal('11800'),
    vendor_name: str = 'Vendor A',
    source: str = 'gstr2b',
) -> InvoiceRecord:
    taxable = (total_value * Decimal('100') / Decimal('118'))
    tax     = total_value - taxable
    return InvoiceRecord(
        source=source,
        vendor_gstin=gstin,
        invoice_number=inv,
        invoice_date=inv_date,
        supply_type=SupplyType.B2B,
        taxable_value=taxable,
        igst=tax,
        cgst=Decimal('0'),
        sgst=Decimal('0'),
        cess=Decimal('0'),
        total_tax=tax,
        total_value=total_value,
        gst_rate=Decimal('18'),
        itc_available=True,
        itc_eligible_amount=tax,
        is_reverse_charge=False,
        vendor_name=vendor_name,
        raw_source_key=f'raw:t:j:{inv}',
    )


# ─── classify_period_mismatch ─────────────────────────────────────────────────

class TestClassifyPeriodMismatch:
    def test_prior_month_late_filing(self):
        g = _r(inv_date=date(2024, 2, 15))   # 1 month before period
        assert classify_period_mismatch(g, 2024, 3) == 'PRIOR_MONTH_LATE_FILING'

    def test_stale_invoice_claimable_two_months(self):
        g = _r(inv_date=date(2024, 1, 10))
        assert classify_period_mismatch(g, 2024, 3) == 'STALE_INVOICE_CLAIMABLE'

    def test_stale_invoice_claimable_three_months(self):
        g = _r(inv_date=date(2023, 12, 10))
        assert classify_period_mismatch(g, 2024, 3) == 'STALE_INVOICE_CLAIMABLE'

    def test_very_old_invoice(self):
        g = _r(inv_date=date(2023, 5, 1))   # ~10 months before period
        assert classify_period_mismatch(g, 2024, 3) == 'VERY_OLD_INVOICE'

    def test_future_dated_invoice(self):
        g = _r(inv_date=date(2024, 4, 5))   # after period end
        assert classify_period_mismatch(g, 2024, 3) == 'FUTURE_DATED_INVOICE'

    def test_current_period_not_booked(self):
        g = _r(inv_date=date(2024, 3, 15))   # inside period
        assert classify_period_mismatch(g, 2024, 3) == 'CURRENT_PERIOD_NOT_BOOKED'


# ─── amount_collision_risk ────────────────────────────────────────────────────

class TestAmountCollisionRisk:
    def test_low_risk_unique_amount(self):
        pr  = _r(source='purchase_register', total_value=Decimal('11800'))
        g   = _r(total_value=Decimal('11800'))
        all_2b = [g, _r(inv='X', total_value=Decimal('99999'))]
        all_pr = [pr]
        assert amount_collision_risk(pr, g, all_pr, all_2b) is False

    def test_high_risk_two_other_2b_same_amount(self):
        pr = _r(source='purchase_register', total_value=Decimal('11800'))
        g  = _r(total_value=Decimal('11800'))
        # Two OTHER 2B records with same amount but different GSTINs
        other_a = _r(gstin='27AAAAC0000A1ZW', inv='OA', total_value=Decimal('11800'))
        other_b = _r(gstin='07AAAAC0000A1ZW', inv='OB', total_value=Decimal('11800'))
        all_2b  = [g, other_a, other_b]
        assert amount_collision_risk(pr, g, [pr], all_2b) is True

    def test_high_risk_two_other_pr_same_amount(self):
        pr = _r(source='purchase_register', total_value=Decimal('11800'))
        g  = _r(total_value=Decimal('11800'))
        other_pr1 = _r(source='purchase_register', vendor_name='Vendor B',
                       inv='PR2', total_value=Decimal('11800'))
        other_pr2 = _r(source='purchase_register', vendor_name='Vendor C',
                       inv='PR3', total_value=Decimal('11800'))
        all_pr = [pr, other_pr1, other_pr2]
        assert amount_collision_risk(pr, g, all_pr, [g]) is True

    def test_same_gstin_collisions_dont_count(self):
        # 2B records from the SAME vendor as the matched 2B are not collisions
        pr = _r(source='purchase_register', total_value=Decimal('11800'))
        g  = _r(total_value=Decimal('11800'))
        same_gstin_other = _r(inv='OB', total_value=Decimal('11800'))   # same GSTIN
        assert amount_collision_risk(pr, g, [pr], [g, same_gstin_other]) is False


# ─── detect_decimal_shift ─────────────────────────────────────────────────────

class TestDetectDecimalShift:
    def test_no_shift(self):
        pr = _r(source='purchase_register', total_value=Decimal('11800'))
        g  = _r(total_value=Decimal('11800'))
        is_shift, correct = detect_decimal_shift(pr, g)
        assert is_shift is False
        assert correct == pr.total_value

    def test_10x_pr_data_entry_error(self):
        # Pentagon-class: PR has extra zero (10× too big)
        pr = _r(source='purchase_register', total_value=Decimal('118000'))
        g  = _r(total_value=Decimal('11800'))
        is_shift, correct = detect_decimal_shift(pr, g)
        assert is_shift is True
        assert correct == g.total_value

    def test_100x_pr(self):
        pr = _r(source='purchase_register', total_value=Decimal('1180000'))
        g  = _r(total_value=Decimal('11800'))
        is_shift, _ = detect_decimal_shift(pr, g)
        assert is_shift is True

    def test_0_1_pr_decimal_shift_down(self):
        pr = _r(source='purchase_register', total_value=Decimal('1180'))
        g  = _r(total_value=Decimal('11800'))
        is_shift, _ = detect_decimal_shift(pr, g)
        assert is_shift is True

    def test_zero_2b_total_does_not_crash(self):
        pr = _r(source='purchase_register', total_value=Decimal('11800'))
        g  = _r(total_value=Decimal('0'))
        is_shift, _ = detect_decimal_shift(pr, g)
        assert is_shift is False

    def test_close_but_not_exactly_10x_no_shift(self):
        # 11900 vs 11800 — within ±1% but NOT a 10× ratio
        pr = _r(source='purchase_register', total_value=Decimal('11900'))
        g  = _r(total_value=Decimal('11800'))
        is_shift, _ = detect_decimal_shift(pr, g)
        assert is_shift is False


# ─── check_invoice_number_collision ───────────────────────────────────────────

class TestCheckInvoiceNumberCollision:
    def test_no_collision(self):
        all_2b = [_r(inv='INV001'), _r(gstin='27AAAAC0000A1ZW', inv='INV002')]
        count = check_invoice_number_collision(
            'INV001', 'Vendor A', all_2b, normalise_invoice_number,
        )
        assert count == 1

    def test_invoice_5_collision_multiple_gstins(self):
        # Failure-mode case: invoice number '5' appears under several vendors
        all_2b = [
            _r(gstin='29AAAAC0000A1ZW', inv='5'),
            _r(gstin='27AAAAC0000A1ZW', inv='5'),
            _r(gstin='07AAAAC0000A1ZW', inv='5'),
        ]
        count = check_invoice_number_collision(
            '5', 'Some Vendor', all_2b, normalise_invoice_number,
        )
        assert count == 3

    def test_empty_query(self):
        count = check_invoice_number_collision(
            '', 'X', [_r()], normalise_invoice_number,
        )
        assert count == 0

    def test_same_gstin_duplicate_counts_once(self):
        # Same GSTIN with same invoice twice → still 1 distinct GSTIN
        all_2b = [_r(inv='INV001'), _r(inv='INV001')]
        count = check_invoice_number_collision(
            'INV001', 'V', all_2b, normalise_invoice_number,
        )
        assert count == 1
