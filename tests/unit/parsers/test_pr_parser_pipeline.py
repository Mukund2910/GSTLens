"""Tests for the new PR parser pipeline: cell_type_hint, build_preview,
parse_date_robust, parse_amount_robust, should_skip_row, end-to-end extraction.

Covers Failure Modes Quick Reference rows:
  - "bool crashes date parser" → bool guard before int
  - "Date parsed as wrong year" → dayfirst=True everywhere
  - "Tally total row at end of file" → blank_invoice_number signal catches it
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import openpyxl
import pytest

from gst_ia_core.parsers.pr_parser import (
    ExtractionReport,
    cell_type_hint,
    build_preview,
    extract_pr_records_excel,
    extract_pr_records_csv,
    parse_amount_robust,
    parse_date_robust,
    parse_purchase_register,
    should_skip_row,
)
from gst_ia_core.parsers.pr_format_detector import FormatDetectionResult


# ─── cell_type_hint — all 7 type classes ──────────────────────────────────────

class TestCellTypeHint:
    def test_none(self):
        assert cell_type_hint(None) is None

    def test_bool_true(self):
        # bool must be guarded BEFORE int — otherwise '<num>' would be returned
        assert cell_type_hint(True) == 'text:True'

    def test_bool_false(self):
        assert cell_type_hint(False) == 'text:False'

    def test_datetime(self):
        assert cell_type_hint(datetime(2024, 3, 1, 12, 0)) == '<date>'

    def test_date(self):
        assert cell_type_hint(date(2024, 3, 1)) == '<date>'

    def test_int(self):
        # No value should leak — only the type
        assert cell_type_hint(123456) == '<num>'

    def test_float(self):
        assert cell_type_hint(123456.78) == '<num>'

    def test_gstin_string(self):
        # First 6 chars only; value never fully revealed
        h = cell_type_hint('29AAAAC0000A1ZW')
        assert h == '<gstin:29AAAA...>'

    def test_amount_string_with_rupee(self):
        assert cell_type_hint('₹1,23,456.50') == '<num>'

    def test_amount_string_with_rs(self):
        # Pure number after stripping Rs.,, → matches amount pattern
        assert cell_type_hint('1,23,456.50') == '<num>'

    def test_text_truncated_to_25(self):
        long = 'A' * 50
        result = cell_type_hint(long)
        assert result is not None
        assert result.startswith('text:')
        assert len(result) == len('text:') + 25

    def test_empty_string(self):
        assert cell_type_hint('') is None

    def test_whitespace_only(self):
        assert cell_type_hint('   ') is None


# ─── parse_date_robust ────────────────────────────────────────────────────────

class TestParseDateRobust:
    def test_none(self):
        assert parse_date_robust(None) is None

    def test_bool_returns_none(self):
        # bool is a subclass of int — must be caught before the int branch
        assert parse_date_robust(True) is None
        assert parse_date_robust(False) is None

    def test_date_passthrough(self):
        assert parse_date_robust(date(2024, 3, 1)) == date(2024, 3, 1)

    def test_datetime_returns_date(self):
        assert parse_date_robust(datetime(2024, 3, 1, 12, 0)) == date(2024, 3, 1)

    def test_excel_serial_int(self):
        # 44927 = 2023-01-01 (1899-12-30 + 44927 days)
        assert parse_date_robust(44927) == date(2023, 1, 1)

    def test_excel_serial_float(self):
        assert parse_date_robust(44927.0) == date(2023, 1, 1)

    def test_excel_serial_zero_returns_none(self):
        assert parse_date_robust(0) is None

    def test_excel_serial_negative_returns_none(self):
        assert parse_date_robust(-1) is None

    def test_indian_ddmmyyyy_dayfirst(self):
        # Ambiguous: 03/04/2024 → April 3 (dayfirst=True), not March 4
        assert parse_date_robust('03/04/2024') == date(2024, 4, 3)

    def test_iso_format(self):
        assert parse_date_robust('2024-03-15') == date(2024, 3, 15)

    def test_named_month(self):
        assert parse_date_robust('15-Mar-2024') == date(2024, 3, 15)

    def test_compact_yyyymmdd(self):
        assert parse_date_robust('20240315') == date(2024, 3, 15)

    def test_us_quickbooks_format(self):
        # In strict format list, %m/%d/%Y comes after %d/%m/%Y so 03/15/2024
        # parses as US-style (15 is too large to be a month)
        assert parse_date_robust('03/15/2024') == date(2024, 3, 15)

    def test_long_named_month(self):
        assert parse_date_robust('March 15, 2024') == date(2024, 3, 15)

    def test_sentinel_nan(self):
        assert parse_date_robust('nan') is None

    def test_sentinel_dash(self):
        assert parse_date_robust('-') is None

    def test_sentinel_na(self):
        assert parse_date_robust('n/a') is None

    def test_garbage(self):
        assert parse_date_robust('hello world') is None


# ─── parse_amount_robust ──────────────────────────────────────────────────────

class TestParseAmountRobust:
    def test_none(self):
        assert parse_amount_robust(None) == Decimal('0')

    def test_bool(self):
        # bool must NOT be treated as 1/0 — return 0 Decimal
        assert parse_amount_robust(True) == Decimal('0')
        assert parse_amount_robust(False) == Decimal('0')

    def test_int(self):
        assert parse_amount_robust(1234) == Decimal('1234')

    def test_float(self):
        assert parse_amount_robust(1234.56) == Decimal('1234.56')

    def test_decimal_passthrough(self):
        assert parse_amount_robust(Decimal('99.99')) == Decimal('99.99')

    def test_rs_prefix_preserves_decimal(self):
        # The decimal point must NOT be stripped by the Rs./currency cleaner
        assert parse_amount_robust('Rs.1,23,456.50') == Decimal('123456.50')

    def test_rupee_prefix(self):
        assert parse_amount_robust('₹1,234.50') == Decimal('1234.50')

    def test_indian_comma_formatting(self):
        assert parse_amount_robust('1,23,456.78') == Decimal('123456.78')

    def test_parentheses_negative(self):
        assert parse_amount_robust('(1000)') == Decimal('-1000')

    def test_trailing_minus_negative(self):
        assert parse_amount_robust('1000-') == Decimal('-1000')

    def test_garbage_returns_zero(self):
        assert parse_amount_robust('hello') == Decimal('0')

    def test_empty_string(self):
        assert parse_amount_robust('') == Decimal('0')

    def test_only_dash(self):
        assert parse_amount_robust('-') == Decimal('0')


# ─── should_skip_row ──────────────────────────────────────────────────────────

class TestShouldSkipRow:
    _col_map = {'invoice_number': 1, 'vendor_name': 0, 'date': 2, 'taxable': 3}

    def test_blank_row(self):
        skip, reason = should_skip_row(
            [None, None, None, None], self._col_map, 'blank_invoice_number', 5,
        )
        assert skip is True
        assert reason == 'blank_row'

    def test_header_repetition(self):
        skip, reason = should_skip_row(
            ['ABC', 'INVOICE NO', None, None], self._col_map, 'blank_invoice_number', 5,
        )
        assert skip is True
        assert reason == 'header_repetition'

    def test_blank_invoice_signal(self):
        skip, reason = should_skip_row(
            ['ABC', '', None, None], self._col_map, 'blank_invoice_number', 5,
        )
        assert skip is True
        assert reason == 'blank_invoice_number'

    def test_total_in_name_col_signal(self):
        skip, reason = should_skip_row(
            ['Grand Total', '', None, None], self._col_map, 'total_in_name_col', 5,
        )
        assert skip is True
        assert reason == 'total_row'

    def test_universal_total_catch(self):
        # Even with blank_invoice_number signal, TOTAL row is caught
        skip, reason = should_skip_row(
            ['TOTAL', '', None, None], self._col_map, 'end_of_file', 5,
        )
        assert skip is True
        assert reason == 'total_row'

    def test_normal_row_not_skipped(self):
        skip, reason = should_skip_row(
            ['Vendor X', 'INV001', date(2024, 3, 1), 1000],
            self._col_map, 'blank_invoice_number', 5,
        )
        assert skip is False
        assert reason == ''

    def test_tally_total_at_end_of_file(self):
        # Failure mode: "Tally total row at end of file" — blank_invoice_number catches it
        skip, reason = should_skip_row(
            ['Total', '', None, None], self._col_map, 'blank_invoice_number', 99,
        )
        assert skip is True
        assert reason in ('blank_invoice_number', 'total_row')


# ─── extract_pr_records_excel — end-to-end ────────────────────────────────────

def _make_excel(tmp_path, rows: list) -> str:
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    p = tmp_path / 'pr.xlsx'
    wb.save(p)
    return str(p)


def _det(col_map, data_start_row=1, skip_signal='blank_invoice_number',
         best_sheet='Sheet') -> FormatDetectionResult:
    return FormatDetectionResult(
        best_sheet=best_sheet,
        header_row=max(0, data_start_row - 1),
        data_start_row=data_start_row,
        skip_row_signal=skip_signal,
        column_map=col_map,
    )


class TestExtractExcel:
    """End-to-end extraction with synthetic Excel files."""

    @pytest.fixture
    def col_map(self):
        return {
            'date':           0,
            'vendor_name':    1,
            'vendor_gstin':   2,
            'invoice_number': 3,
            'taxable':        4,
            'igst':           5,
            'cgst':           6,
            'sgst':           7,
            'cess':           8,
            'total_tax':      None,
        }

    def test_negative_amount_included_and_flagged(self, tmp_path, col_map):
        rows = [
            ['Date', 'Vendor', 'GSTIN', 'Invoice', 'Taxable', 'IGST', 'CGST', 'SGST', 'Cess'],
            [date(2024, 3, 15), 'Vendor A', '29AAAAC0000A1ZW', 'INV001',
             -10000, 0, -900, -900, 0],
        ]
        # Patch workbook active sheet name on the detection
        path = _make_excel(tmp_path, rows)
        wb = openpyxl.load_workbook(path, read_only=True)
        active_sheet = wb.sheetnames[0]
        wb.close()
        detection = _det(col_map, data_start_row=1, best_sheet=active_sheet)
        records, _, report = extract_pr_records_excel(path, detection)
        assert len(records) == 1
        assert records[0].taxable_value == Decimal('-10000')
        # warnings include a negative-taxable note
        assert any('negative taxable' in w.lower() for w in report.warnings)

    def test_unparseable_date_skipped(self, tmp_path, col_map):
        rows = [
            ['Date', 'Vendor', 'GSTIN', 'Invoice', 'Taxable', 'IGST', 'CGST', 'SGST', 'Cess'],
            ['not-a-date', 'Vendor A', '29AAAAC0000A1ZW', 'INV001',
             10000, 0, 900, 900, 0],
            [date(2024, 3, 15), 'Vendor B', '29AAAAC0000A1ZW', 'INV002',
             10000, 0, 900, 900, 0],
        ]
        path = _make_excel(tmp_path, rows)
        wb = openpyxl.load_workbook(path, read_only=True)
        active_sheet = wb.sheetnames[0]
        wb.close()
        detection = _det(col_map, data_start_row=1, best_sheet=active_sheet)
        records, _, report = extract_pr_records_excel(path, detection)
        assert len(records) == 1
        assert records[0].invoice_number == 'INV002'
        assert report.skip_reasons.get('unparseable_date') == 1
        assert any('unparseable date' in e.lower() for e in report.errors)

    def test_missing_invoice_number_skipped(self, tmp_path, col_map):
        rows = [
            ['Date', 'Vendor', 'GSTIN', 'Invoice', 'Taxable', 'IGST', 'CGST', 'SGST', 'Cess'],
            [date(2024, 3, 15), 'Vendor A', '29AAAAC0000A1ZW', '',
             10000, 0, 900, 900, 0],
        ]
        path = _make_excel(tmp_path, rows)
        wb = openpyxl.load_workbook(path, read_only=True)
        active_sheet = wb.sheetnames[0]
        wb.close()
        detection = _det(col_map, data_start_row=1, best_sheet=active_sheet)
        records, _, report = extract_pr_records_excel(path, detection)
        # blank inv → caught by signal as blank_invoice_number (not as missing_invoice_number)
        assert len(records) == 0
        assert report.rows_skipped_total >= 1

    def test_tally_total_row_at_end_skipped(self, tmp_path, col_map):
        rows = [
            ['Date', 'Vendor', 'GSTIN', 'Invoice', 'Taxable', 'IGST', 'CGST', 'SGST', 'Cess'],
            [date(2024, 3, 15), 'Vendor A', '29AAAAC0000A1ZW', 'INV001',
             10000, 0, 900, 900, 0],
            ['Total', '', '', '', 10000, 0, 900, 900, 0],   # total row with blank inv
        ]
        path = _make_excel(tmp_path, rows)
        wb = openpyxl.load_workbook(path, read_only=True)
        active_sheet = wb.sheetnames[0]
        wb.close()
        detection = _det(col_map, data_start_row=1, best_sheet=active_sheet)
        records, _, report = extract_pr_records_excel(path, detection)
        assert len(records) == 1
        # row skipped via blank_invoice_number or total_row
        assert report.rows_skipped_total >= 1

    def test_zero_amount_included(self, tmp_path, col_map):
        rows = [
            ['Date', 'Vendor', 'GSTIN', 'Invoice', 'Taxable', 'IGST', 'CGST', 'SGST', 'Cess'],
            [date(2024, 3, 15), 'Vendor A', '29AAAAC0000A1ZW', 'ZERO001',
             0, 0, 0, 0, 0],
        ]
        path = _make_excel(tmp_path, rows)
        wb = openpyxl.load_workbook(path, read_only=True)
        active_sheet = wb.sheetnames[0]
        wb.close()
        detection = _det(col_map, data_start_row=1, best_sheet=active_sheet)
        records, _, _ = extract_pr_records_excel(path, detection)
        assert len(records) == 1
        assert records[0].taxable_value == Decimal('0')

    def test_end_to_end_parse_purchase_register(self, tmp_path):
        # Headers match generic_custom_excel signature → deterministic detection,
        # no LLM call required.
        rows = [
            ['Date', 'Vendor Name', 'GSTIN', 'Invoice No',
             'Taxable', 'IGST', 'CGST', 'SGST', 'Cess'],
            [date(2024, 3, 15), 'Vendor A', '29AAAAC0000A1ZW', 'INV001',
             10000, 0, 900, 900, 0],
            [date(2024, 3, 16), 'Vendor B', '27AAAAC0000A1ZW', 'INV002',
             20000, 3600, 0, 0, 0],
            ['Total', '', '', '', 30000, 3600, 900, 900, 0],   # total row
        ]
        path = _make_excel(tmp_path, rows)

        result = parse_purchase_register(path, period_year=2024, period_month=3)

        assert result['format_detected'] == 'generic_custom_excel'
        assert len(result['records']) == 2
        assert result['records'][0].invoice_number == 'INV001'
        assert result['records'][1].invoice_number == 'INV002'
        assert isinstance(result['report'], ExtractionReport)
        # The total row should have been skipped
        assert result['report'].rows_skipped_total >= 1

    def test_total_tax_fallback_when_components_zero(self, tmp_path):
        # When breakdown is zero but a total_tax column has a value, use it.
        col_map = {
            'date':           0,
            'vendor_name':    1,
            'vendor_gstin':   2,
            'invoice_number': 3,
            'taxable':        4,
            'igst':           5,
            'cgst':           6,
            'sgst':           7,
            'cess':           8,
            'total_tax':      9,
        }
        rows = [
            ['Date', 'Vendor', 'GSTIN', 'Invoice', 'Taxable',
             'IGST', 'CGST', 'SGST', 'Cess', 'Total Tax'],
            [date(2024, 3, 15), 'Vendor A', '29AAAAC0000A1ZW', 'INV001',
             10000, 0, 0, 0, 0, 1800],
        ]
        path = _make_excel(tmp_path, rows)
        wb = openpyxl.load_workbook(path, read_only=True)
        active_sheet = wb.sheetnames[0]
        wb.close()
        detection = _det(col_map, data_start_row=1, best_sheet=active_sheet)
        records, _, _ = extract_pr_records_excel(path, detection)
        assert len(records) == 1
        assert records[0].total_tax == Decimal('1800')
