"""Tests for pr_validator.validate_pr_records (Stage 5).

Covers:
  - DATE_TOO_OLD / FUTURE_DATE
  - INTERSTATE_BUT_NO_IGST / INTRASTATE_BUT_HAS_IGST
  - DUPLICATE_IN_PR keeps only first occurrence
  - AMOUNT_INCONSISTENCY / ZERO_AMOUNT / INVALID_GSTIN_FORMAT
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from gst_ia_core.parsers.pr_invoice import Invoice
from gst_ia_core.parsers.pr_validator import validate_pr_records


def _inv(
    invoice_number: str = 'INV001',
    invoice_date: date = date(2024, 3, 15),
    vendor_gstin: str = '29AAAAC0000A1ZW',
    vendor_name: str = 'Vendor A',
    taxable: Decimal = Decimal('10000'),
    igst: Decimal = Decimal('0'),
    cgst: Decimal = Decimal('900'),
    sgst: Decimal = Decimal('900'),
    cess: Decimal = Decimal('0'),
    total_value: Decimal = None,
) -> Invoice:
    total_tax = igst + cgst + sgst + cess
    return Invoice(
        source='purchase_register',
        vendor_gstin=vendor_gstin,
        vendor_name=vendor_name,
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        supply_type='B2B',
        taxable_value=taxable,
        igst=igst, cgst=cgst, sgst=sgst, cess=cess,
        total_tax=total_tax,
        total_value=total_value if total_value is not None else taxable + total_tax,
        itc_available=True,
        itc_eligible_amount=total_tax,
        is_reverse_charge=False,
    )


class TestValidatePrRecords:
    def test_clean_record_no_anomalies(self):
        rec = _inv(invoice_date=date(2024, 3, 15))
        clean, anomalies = validate_pr_records([rec], 2024, 3, '29AABCU9603R1ZA')
        assert clean == [rec]
        # Same state but CGST/SGST is correct → no intra/inter flag
        # vendor_state=29, company_state=29 → intrastate; igst=0; correct
        types = {a['type'] for a in anomalies}
        assert types == set()

    def test_date_too_old_flagged(self):
        rec = _inv(invoice_date=date(2020, 1, 1))
        _, anomalies = validate_pr_records([rec], 2024, 3)
        assert any(a['type'] == 'DATE_TOO_OLD' for a in anomalies)

    def test_future_date_flagged(self):
        rec = _inv(invoice_date=date(2025, 1, 1))
        _, anomalies = validate_pr_records([rec], 2024, 3)
        assert any(a['type'] == 'FUTURE_DATE' for a in anomalies)

    def test_interstate_but_no_igst(self):
        # Vendor state 27 (MH), company state 29 (KA) → interstate
        # But igst=0 and tax > 0 → flag
        rec = _inv(
            vendor_gstin='27AAAAC0000A1ZW',
            igst=Decimal('0'),
            cgst=Decimal('900'),
            sgst=Decimal('900'),
        )
        _, anomalies = validate_pr_records([rec], 2024, 3, '29AABCU9603R1ZA')
        types = {a['type'] for a in anomalies}
        assert 'INTERSTATE_BUT_NO_IGST' in types

    def test_intrastate_but_has_igst(self):
        # Same state (29) → intrastate; igst > 0 → flag
        rec = _inv(
            vendor_gstin='29AAAAC0000A1ZW',
            igst=Decimal('1800'),
            cgst=Decimal('0'),
            sgst=Decimal('0'),
        )
        _, anomalies = validate_pr_records([rec], 2024, 3, '29AABCU9603R1ZA')
        types = {a['type'] for a in anomalies}
        assert 'INTRASTATE_BUT_HAS_IGST' in types

    def test_duplicate_in_pr_keeps_first_only(self):
        # Same vendor + same invoice number → second is duplicate
        rec1 = _inv(invoice_number='DUP001')
        rec2 = _inv(invoice_number='DUP001')   # same → duplicate
        clean, anomalies = validate_pr_records([rec1, rec2], 2024, 3)
        assert len(clean) == 1
        assert clean[0] is rec1   # first occurrence kept
        dup = [a for a in anomalies if a['type'] == 'DUPLICATE_IN_PR']
        assert len(dup) == 1
        assert 'First occurrence at record 0' in dup[0]['detail']

    def test_duplicate_via_normalised_invoice(self):
        # 'INV-001' and 'INV/001' both normalise to the same key
        rec1 = _inv(invoice_number='INV-001')
        rec2 = _inv(invoice_number='INV/001')
        clean, anomalies = validate_pr_records([rec1, rec2], 2024, 3)
        # The validator uses _NON_ALNUM.sub stripping → both become 'INV001'
        assert len(clean) == 1
        assert any(a['type'] == 'DUPLICATE_IN_PR' for a in anomalies)

    def test_amount_inconsistency_flagged(self):
        # taxable + total_tax = 11800 but total_value forced to 99999
        rec = _inv(total_value=Decimal('99999'))
        _, anomalies = validate_pr_records([rec], 2024, 3)
        assert any(a['type'] == 'AMOUNT_INCONSISTENCY' for a in anomalies)

    def test_zero_amount_flagged(self):
        rec = _inv(taxable=Decimal('0'), igst=Decimal('0'),
                   cgst=Decimal('0'), sgst=Decimal('0'))
        _, anomalies = validate_pr_records([rec], 2024, 3)
        assert any(a['type'] == 'ZERO_AMOUNT' for a in anomalies)

    def test_invalid_gstin_format_flagged(self):
        rec = _inv(vendor_gstin='NOT_A_GSTIN')
        _, anomalies = validate_pr_records([rec], 2024, 3)
        assert any(a['type'] == 'INVALID_GSTIN_FORMAT' for a in anomalies)

    def test_no_company_gstin_skips_state_checks(self):
        # No company_gstin → cannot determine inter/intrastate
        rec = _inv(
            vendor_gstin='27AAAAC0000A1ZW',
            igst=Decimal('0'),
            cgst=Decimal('900'),
            sgst=Decimal('900'),
        )
        _, anomalies = validate_pr_records([rec], 2024, 3, '')
        types = {a['type'] for a in anomalies}
        assert 'INTERSTATE_BUT_NO_IGST' not in types
        assert 'INTRASTATE_BUT_HAS_IGST' not in types

    def test_anomalies_carry_record_metadata(self):
        rec = _inv(invoice_number='ANOM001', vendor_gstin='27AAAAC0000A1ZW',
                   igst=Decimal('0'), cgst=Decimal('900'), sgst=Decimal('900'))
        _, anomalies = validate_pr_records([rec], 2024, 3, '29AABCU9603R1ZA')
        assert anomalies
        a = anomalies[0]
        assert a['source'] == 'purchase_register'
        assert a['invoice_number'] == 'ANOM001'
        assert a['vendor'] == 'Vendor A'
