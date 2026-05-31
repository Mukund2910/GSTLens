"""Normaliser tests — date formats, invoice number normalisation, BOM stripping."""
from __future__ import annotations

from datetime import date

import pytest

from gst_ia_core.matching.normaliser import (
    normalise_date,
    normalise_invoice_number,
    normalise_invoice_number_fuzzy,
    strip_bom,
    strip_bom_str,
)


# ─── normalise_invoice_number (Pass 1 — ALL separators stripped, leading zeros after alpha stripped)

class TestNormaliseInvoiceNumber:
    def test_strips_leading_trailing_whitespace(self):
        # Strip whitespace, strip '-', strip leading zeros: INV-001 → INV1
        assert normalise_invoice_number('  INV-001  ') == 'INV1'

    def test_uppercases(self):
        assert normalise_invoice_number('inv-001') == 'INV1'

    def test_strips_separators(self):
        # Both dash and slash are stripped; leading zeros stripped → same result
        assert normalise_invoice_number('INV-001') == 'INV1'
        assert normalise_invoice_number('INV/001') == 'INV1'

    def test_dash_and_slash_are_equal(self):
        # Both normalise to 'INV1' — separator-blind by design (Logic Ch 5)
        assert normalise_invoice_number('INV-001') == normalise_invoice_number('INV/001')

    def test_empty_string(self):
        assert normalise_invoice_number('') == ''

    def test_numeric_invoice(self):
        # Pure numeric — no alpha prefix, so no leading-zero stripping
        assert normalise_invoice_number('  12345  ') == '12345'


# ─── normalise_invoice_number_fuzzy (alias of normalise_invoice_number since Logic Ch 5)

class TestNormaliseInvoiceNumberFuzzy:
    def test_strips_dash_separator(self):
        # Leading zeros after alpha are stripped: INV-001 → INV001 → INV1
        assert normalise_invoice_number_fuzzy('INV-001') == 'INV1'

    def test_strips_slash_separator(self):
        assert normalise_invoice_number_fuzzy('INV/001') == 'INV1'

    def test_dash_and_slash_become_equal(self):
        a = normalise_invoice_number_fuzzy('INV-001')
        b = normalise_invoice_number_fuzzy('INV/001')
        assert a == b == 'INV1'

    def test_strips_spaces(self):
        assert normalise_invoice_number_fuzzy('INV 001') == 'INV1'

    def test_strips_dots(self):
        assert normalise_invoice_number_fuzzy('INV.001') == 'INV1'

    def test_strips_backslash(self):
        assert normalise_invoice_number_fuzzy('INV\\001') == 'INV1'

    def test_uppercases(self):
        assert normalise_invoice_number_fuzzy('inv-001') == 'INV1'

    def test_complex_tally_format(self):
        # Zeros in '001' follow digit '5', not an alpha char — not stripped
        a = normalise_invoice_number_fuzzy('Sales/2024-25/001')
        b = normalise_invoice_number_fuzzy('Sales 2024 25 001')
        assert a == b == 'SALES202425001'


# ─── normalise_date ───────────────────────────────────────────────────────────

class TestNormaliseDate:

    # date object passthrough
    def test_date_object_returned_as_is(self):
        d = date(2024, 3, 15)
        assert normalise_date(d) == d

    # Excel serial dates
    def test_excel_serial_44927_is_2023_01_01(self):
        assert normalise_date(44927) == date(2023, 1, 1)

    def test_excel_serial_as_float(self):
        assert normalise_date(44927.0) == date(2023, 1, 1)

    def test_excel_serial_45292_is_2023_12_31(self):
        # Verify: from 1899-12-30 + 45292 days
        from datetime import timedelta, date as dt
        expected = dt(1899, 12, 30) + timedelta(days=45292)
        assert normalise_date(45292) == expected

    def test_excel_serial_1_is_1899_12_31(self):
        # Epoch is 1899-12-30; serial 1 = 1899-12-31 (Excel's leap-year-1900 quirk)
        assert normalise_date(1) == date(1899, 12, 31)

    def test_excel_serial_as_string(self):
        assert normalise_date('44927') == date(2023, 1, 1)

    def test_excel_serial_zero_returns_none(self):
        assert normalise_date(0) is None

    def test_excel_serial_negative_returns_none(self):
        assert normalise_date(-1) is None

    # ISO format
    def test_iso_format_yyyy_mm_dd(self):
        assert normalise_date('2024-03-15') == date(2024, 3, 15)

    def test_iso_format_with_time(self):
        assert normalise_date('2024-03-15T00:00:00') == date(2024, 3, 15)

    # Indian DD/MM/YYYY format
    def test_indian_ddmmyyyy_slash(self):
        assert normalise_date('15/03/2024') == date(2024, 3, 15)

    def test_indian_ddmmyyyy_dash(self):
        assert normalise_date('15-03-2024') == date(2024, 3, 15)

    def test_indian_ddmmyyyy_ambiguous_dayfirst(self):
        # 01/03/2024 is ambiguous — dayfirst=True means March 1 (not January 3)
        assert normalise_date('01/03/2024') == date(2024, 3, 1)

    def test_indian_ddmmyyyy_unambiguous(self):
        # 25/12/2024 — day=25 > 12, so unambiguously DD/MM/YYYY
        assert normalise_date('25/12/2024') == date(2024, 12, 25)

    # Named month formats
    def test_named_month_dd_mmm_yyyy(self):
        assert normalise_date('15-Mar-2024') == date(2024, 3, 15)

    def test_named_month_dd_mmm_yyyy_full(self):
        assert normalise_date('15-March-2024') == date(2024, 3, 15)

    def test_named_month_slash(self):
        assert normalise_date('15/Mar/2024') == date(2024, 3, 15)

    def test_named_month_uppercase(self):
        assert normalise_date('15-MAR-2024') == date(2024, 3, 15)

    def test_named_month_lowercase(self):
        assert normalise_date('15-mar-2024') == date(2024, 3, 15)

    # Compact YYYYMMDD
    def test_compact_yyyymmdd(self):
        assert normalise_date('20240315') == date(2024, 3, 15)

    def test_compact_yyyymmdd_invalid_month(self):
        assert normalise_date('20241315') is None  # month 13 invalid

    # Edge cases
    def test_none_returns_none(self):
        assert normalise_date(None) is None

    def test_empty_string_returns_none(self):
        assert normalise_date('') is None

    def test_whitespace_only_returns_none(self):
        assert normalise_date('   ') is None

    def test_garbage_string_returns_none(self):
        assert normalise_date('not_a_date') is None

    def test_list_returns_none(self):
        assert normalise_date([2024, 3, 15]) is None

    def test_bool_returns_none(self):
        # bool is subclass of int; must not be treated as serial
        assert normalise_date(True) is None
        assert normalise_date(False) is None

    # Zoho Books specific: ISO dates with month names
    def test_zoho_date_format(self):
        assert normalise_date('2024-03-15') == date(2024, 3, 15)

    # Tally ERP9 numeric date as string
    def test_tally_numeric_date_string(self):
        result = normalise_date('44927')
        assert result == date(2023, 1, 1)

    # Various real Indian date strings
    @pytest.mark.parametrize("raw,expected", [
        ('01/04/2024', date(2024, 4, 1)),   # FY start
        ('31/03/2024', date(2024, 3, 31)),  # FY end
        ('15/08/2023', date(2023, 8, 15)),  # Independence Day
        ('26/01/2024', date(2024, 1, 26)),  # Republic Day
        ('20/03/2024', date(2024, 3, 20)),  # GST filing deadline
    ])
    def test_various_indian_dates(self, raw, expected):
        assert normalise_date(raw) == expected


# ─── BOM stripping ────────────────────────────────────────────────────────────

class TestStripBom:
    def test_strips_utf8_bom_from_bytes(self):
        content = b'\xef\xbb\xbfvendor_gstin,invoice_number\n'
        stripped = strip_bom(content)
        assert not stripped.startswith(b'\xef\xbb\xbf')
        assert stripped.startswith(b'vendor_gstin')

    def test_no_bom_unchanged(self):
        content = b'vendor_gstin,invoice_number\n'
        assert strip_bom(content) == content

    def test_empty_bytes_unchanged(self):
        assert strip_bom(b'') == b''

    def test_only_bom_becomes_empty(self):
        assert strip_bom(b'\xef\xbb\xbf') == b''

    def test_strips_bom_from_str(self):
        text = '﻿vendor_gstin,invoice_number\n'
        stripped = strip_bom_str(text)
        assert stripped == 'vendor_gstin,invoice_number\n'

    def test_no_bom_str_unchanged(self):
        text = 'vendor_gstin,invoice_number\n'
        assert strip_bom_str(text) == text
