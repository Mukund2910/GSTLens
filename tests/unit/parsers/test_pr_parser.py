"""PR Parser tests — all 8 source systems, detection, streaming, BOM stripping."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from gst_ia_core.parsers.pr_parser import PRParser, PRParseError, SourceSystem
from gst_ia_core.models.request import ErrorCode

FIXTURES = Path(__file__).parents[2] / 'fixtures' / 'purchase_registers'

TENANT = 'tenant_pr'
JOB = 'job_pr'

# Expected 5 data invoices per fixture (modulo skipped summary rows)
EXPECTED_RECORDS = 5

# Vendor GSTINs in fixture data
EXPECTED_GSTINS = {
    '27AAAAC0000A1Z0',
    '29AAAAC0000A1ZW',
    '33AAAAC0000A1Z7',
    '07AAAAC0000A1Z2',
    '24AAAAC0000A1Z6',
}


@pytest.fixture
def parser() -> PRParser:
    return PRParser(tenant_id=TENANT, job_id=JOB)


# ─── Source system detection ──────────────────────────────────────────────────

class TestSourceSystemDetection:
    def test_detects_tally_erp9(self, parser):
        assert parser.detect_source_system(FIXTURES / 'tally_erp9.xlsx') == SourceSystem.TALLY_ERP9

    def test_detects_tally_prime(self, parser):
        assert parser.detect_source_system(FIXTURES / 'tally_prime.xlsx') == SourceSystem.TALLY_PRIME

    def test_detects_busy_accounting(self, parser):
        assert parser.detect_source_system(FIXTURES / 'busy_accounting.xlsx') == SourceSystem.BUSY

    def test_detects_zoho_books(self, parser):
        assert parser.detect_source_system(FIXTURES / 'zoho_books.xlsx') == SourceSystem.ZOHO

    def test_detects_quickbooks_india(self, parser):
        assert parser.detect_source_system(FIXTURES / 'quickbooks_india.xlsx') == SourceSystem.QUICKBOOKS

    def test_detects_marg_erp(self, parser):
        assert parser.detect_source_system(FIXTURES / 'marg_erp.xlsx') == SourceSystem.MARG

    def test_detects_manual_excel(self, parser):
        assert parser.detect_source_system(FIXTURES / 'manual_excel.xlsx') == SourceSystem.MANUAL_EXCEL

    def test_detects_csv_as_csv_generic(self, parser):
        assert parser.detect_source_system(FIXTURES / 'csv_generic.csv') == SourceSystem.CSV_GENERIC


# ─── Record count — data rows only (no header/total/summary rows) ─────────────

class TestRecordCounts:
    def test_tally_erp9_record_count(self, parser):
        # 5 data rows + 1 "Total" row → parser skips Total row → 5 records
        records = parser.parse(FIXTURES / 'tally_erp9.xlsx')
        assert len(records) == EXPECTED_RECORDS

    def test_tally_prime_record_count(self, parser):
        records = parser.parse(FIXTURES / 'tally_prime.xlsx')
        assert len(records) == EXPECTED_RECORDS

    def test_busy_accounting_record_count(self, parser):
        # 5 data rows + 2 summary rows → parser skips summary rows → 5 records
        records = parser.parse(FIXTURES / 'busy_accounting.xlsx')
        assert len(records) == EXPECTED_RECORDS

    def test_zoho_books_record_count(self, parser):
        records = parser.parse(FIXTURES / 'zoho_books.xlsx')
        assert len(records) == EXPECTED_RECORDS

    def test_quickbooks_india_record_count(self, parser):
        records = parser.parse(FIXTURES / 'quickbooks_india.xlsx')
        assert len(records) == EXPECTED_RECORDS

    def test_marg_erp_record_count(self, parser):
        records = parser.parse(FIXTURES / 'marg_erp.xlsx')
        assert len(records) == EXPECTED_RECORDS

    def test_manual_excel_record_count(self, parser):
        records = parser.parse(FIXTURES / 'manual_excel.xlsx')
        assert len(records) == EXPECTED_RECORDS

    def test_csv_generic_record_count(self, parser):
        records = parser.parse(FIXTURES / 'csv_generic.csv')
        assert len(records) == EXPECTED_RECORDS


# ─── source field = 'purchase_register' on all records ───────────────────────

class TestSourceField:
    @pytest.mark.parametrize("fname", [
        'tally_erp9.xlsx', 'tally_prime.xlsx', 'busy_accounting.xlsx',
        'zoho_books.xlsx', 'quickbooks_india.xlsx', 'marg_erp.xlsx',
        'manual_excel.xlsx', 'csv_generic.csv',
    ])
    def test_source_is_purchase_register(self, parser, fname):
        records = parser.parse(FIXTURES / fname)
        assert all(r.source == 'purchase_register' for r in records)


# ─── GSTIN extraction ────────────────────────────────────────────────────────

class TestGSTINExtraction:
    @pytest.mark.parametrize("fname", [
        'tally_erp9.xlsx', 'tally_prime.xlsx', 'busy_accounting.xlsx',
        'zoho_books.xlsx', 'quickbooks_india.xlsx', 'marg_erp.xlsx',
        'manual_excel.xlsx', 'csv_generic.csv',
    ])
    def test_vendor_gstins_captured(self, parser, fname):
        records = parser.parse(FIXTURES / fname)
        gstins = {r.vendor_gstin for r in records}
        assert gstins == EXPECTED_GSTINS, f'{fname}: got {gstins}'


# ─── Invoice number extraction ────────────────────────────────────────────────

class TestInvoiceNumbers:
    @pytest.mark.parametrize("fname", [
        'tally_erp9.xlsx', 'tally_prime.xlsx', 'busy_accounting.xlsx',
        'zoho_books.xlsx', 'quickbooks_india.xlsx', 'marg_erp.xlsx',
        'manual_excel.xlsx', 'csv_generic.csv',
    ])
    def test_invoice_numbers_not_empty(self, parser, fname):
        records = parser.parse(FIXTURES / fname)
        assert all(r.invoice_number for r in records)

    def test_tally_erp9_specific_invoice(self, parser):
        records = parser.parse(FIXTURES / 'tally_erp9.xlsx')
        inv_nums = {r.invoice_number for r in records}
        assert 'INV/2024/001' in inv_nums


# ─── Date parsing ─────────────────────────────────────────────────────────────

class TestDateParsing:
    @pytest.mark.parametrize("fname", [
        'tally_erp9.xlsx', 'tally_prime.xlsx', 'busy_accounting.xlsx',
        'zoho_books.xlsx', 'quickbooks_india.xlsx', 'marg_erp.xlsx',
        'manual_excel.xlsx', 'csv_generic.csv',
    ])
    def test_all_records_have_valid_dates(self, parser, fname):
        from datetime import date
        records = parser.parse(FIXTURES / fname)
        for r in records:
            assert isinstance(r.invoice_date, date), f'{fname}: {r.invoice_number} has no date'

    def test_zoho_iso_date_parsed(self, parser):
        from datetime import date
        records = parser.parse(FIXTURES / 'zoho_books.xlsx')
        # Zoho uses ISO dates: 2024-03-15 etc.
        dates = {r.invoice_date for r in records}
        assert date(2024, 3, 15) in dates


# ─── Decimal enforcement ──────────────────────────────────────────────────────

class TestDecimalEnforcement:
    @pytest.mark.parametrize("fname", [
        'tally_erp9.xlsx', 'tally_prime.xlsx', 'busy_accounting.xlsx',
        'zoho_books.xlsx', 'quickbooks_india.xlsx', 'marg_erp.xlsx',
        'manual_excel.xlsx', 'csv_generic.csv',
    ])
    def test_all_money_fields_are_decimal(self, parser, fname):
        records = parser.parse(FIXTURES / fname)
        for r in records:
            assert isinstance(r.taxable_value, Decimal)
            assert isinstance(r.igst, Decimal)
            assert isinstance(r.cgst, Decimal)
            assert isinstance(r.sgst, Decimal)
            assert isinstance(r.cess, Decimal)
            assert isinstance(r.total_tax, Decimal)
            assert isinstance(r.total_value, Decimal)


# ─── Zoho currency stripping ──────────────────────────────────────────────────

class TestZohoCurrencyStripping:
    def test_zoho_amounts_parsed_correctly(self, parser):
        records = parser.parse(FIXTURES / 'zoho_books.xlsx')
        # First Zoho invoice: 100000 taxable + 18000 IGST = 118000 total
        inv = next(r for r in records if r.invoice_number == 'INV/2024/001')
        assert inv.taxable_value == Decimal('100000')
        assert inv.igst == Decimal('18000')
        assert inv.total_value == Decimal('118000')


# ─── Tally ERP 9 — multi-row header and total row skipping ───────────────────

class TestTallyERP9Specifics:
    def test_tally_erp9_skips_total_row(self, parser):
        records = parser.parse(FIXTURES / 'tally_erp9.xlsx')
        # No record should have 'Total' as invoice_number
        inv_nums = {r.invoice_number for r in records}
        assert 'Total' not in inv_nums
        assert '' not in inv_nums

    def test_tally_erp9_skips_merged_title_rows(self, parser):
        # 2 title rows + 1 header + 5 data + 1 total = 9 rows; only 5 records
        records = parser.parse(FIXTURES / 'tally_erp9.xlsx')
        assert len(records) == 5

    def test_tally_erp9_gstins_from_gstin_of_party_column(self, parser):
        records = parser.parse(FIXTURES / 'tally_erp9.xlsx')
        gstins = {r.vendor_gstin for r in records}
        assert '27AAAAC0000A1Z0' in gstins


# ─── Busy Accounting — vendor group summary row skipping ─────────────────────

class TestBusyAccountingSpecifics:
    def test_busy_skips_summary_rows(self, parser):
        records = parser.parse(FIXTURES / 'busy_accounting.xlsx')
        # Summary rows have no GSTIN → skipped → exactly 5 data records
        assert len(records) == 5
        for r in records:
            assert r.vendor_gstin, 'Blank GSTIN got through (summary row not skipped)'


# ─── Manual Excel — fuzzy column matching ─────────────────────────────────────

class TestManualExcelFuzzy:
    def test_manual_excel_maps_supplier_gst_to_vendor_gstin(self, parser):
        records = parser.parse(FIXTURES / 'manual_excel.xlsx')
        gstins = {r.vendor_gstin for r in records}
        assert '27AAAAC0000A1Z0' in gstins

    def test_manual_excel_maps_tax_invoice_no_to_invoice_number(self, parser):
        records = parser.parse(FIXTURES / 'manual_excel.xlsx')
        inv_nums = {r.invoice_number for r in records}
        assert 'INV/2024/001' in inv_nums

    def test_manual_excel_maps_taxable_value_to_taxable_value(self, parser):
        records = parser.parse(FIXTURES / 'manual_excel.xlsx')
        inv = next(r for r in records if r.invoice_number == 'INV/2024/001')
        assert inv.taxable_value == Decimal('100000')


# ─── CSV Generic — BOM stripping ─────────────────────────────────────────────

class TestCSVGenericBOM:
    def test_csv_bom_stripped(self):
        # Verify raw file starts with BOM
        raw = (FIXTURES / 'csv_generic.csv').read_bytes()
        assert raw[:3] == b'\xef\xbb\xbf'

    def test_csv_parsed_correctly_despite_bom(self, parser):
        records = parser.parse(FIXTURES / 'csv_generic.csv')
        assert len(records) == 5

    def test_csv_first_gstin_not_mangled_by_bom(self, parser):
        # If BOM not stripped, first GSTIN would have BOM prefix
        records = parser.parse(FIXTURES / 'csv_generic.csv')
        for r in records:
            assert not r.vendor_gstin.startswith('﻿')
            assert not r.vendor_gstin.startswith('\xef\xbb\xbf')


# ─── streaming (read_only=True) confirmation ──────────────────────────────────

class TestStreamingParse:
    def test_excel_loaded_read_only(self, monkeypatch, parser):
        """Confirm read_only=True is passed to openpyxl.load_workbook."""
        import gst_ia_core.parsers.pr_parser as pr_mod
        calls: list[dict] = []
        original = pr_mod.openpyxl.load_workbook

        def tracking_load(path, **kwargs):
            calls.append(kwargs)
            return original(path, **kwargs)

        monkeypatch.setattr(pr_mod.openpyxl, 'load_workbook', tracking_load)
        parser.parse(FIXTURES / 'tally_prime.xlsx')
        # Both calls (detect + parse) should use read_only=True
        assert all(c.get('read_only') is True for c in calls)


# ─── raw_source_key ───────────────────────────────────────────────────────────

class TestRawSourceKey:
    @pytest.mark.parametrize("fname", [
        'tally_erp9.xlsx', 'tally_prime.xlsx', 'busy_accounting.xlsx',
        'zoho_books.xlsx', 'quickbooks_india.xlsx', 'marg_erp.xlsx',
        'manual_excel.xlsx', 'csv_generic.csv',
    ])
    def test_raw_source_key_format(self, parser, fname):
        records = parser.parse(FIXTURES / fname)
        for r in records:
            assert r.raw_source_key.startswith('raw:')
            assert TENANT in r.raw_source_key
            assert JOB in r.raw_source_key

    def test_raw_source_keys_unique_within_file(self, parser):
        records = parser.parse(FIXTURES / 'tally_erp9.xlsx')
        keys = [r.raw_source_key for r in records]
        assert len(keys) == len(set(keys))


# ─── Error handling ───────────────────────────────────────────────────────────

class TestErrorHandling:
    def test_missing_file_raises_parse_error(self, parser, tmp_path):
        with pytest.raises(PRParseError) as exc_info:
            parser.parse(tmp_path / 'nonexistent.xlsx')
        assert exc_info.value.code == ErrorCode.PR_FORMAT_UNRECOGNISED

    def test_unsupported_extension_raises(self, parser, tmp_path):
        bad = tmp_path / 'file.txt'
        bad.write_text('data')
        with pytest.raises(PRParseError) as exc_info:
            parser.parse(bad)
        assert exc_info.value.code == ErrorCode.PR_FORMAT_UNRECOGNISED

    def test_unrecognised_excel_raises_format_error(self, parser, tmp_path):
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(['Foo', 'Bar', 'Baz'])  # no recognisable columns
        ws.append([1, 2, 3])
        path = tmp_path / 'unknown.xlsx'
        wb.save(path)
        with pytest.raises(PRParseError) as exc_info:
            parser.parse(path)
        assert exc_info.value.code == ErrorCode.PR_FORMAT_UNRECOGNISED

    def test_different_tenant_produces_different_keys(self):
        p1 = PRParser(tenant_id='tenant_X', job_id='job_1')
        p2 = PRParser(tenant_id='tenant_Y', job_id='job_1')
        r1 = p1.parse(FIXTURES / 'tally_prime.xlsx')
        r2 = p2.parse(FIXTURES / 'tally_prime.xlsx')
        keys1 = {r.raw_source_key for r in r1}
        keys2 = {r.raw_source_key for r in r2}
        assert keys1.isdisjoint(keys2)


# ─── Tax arithmetic ───────────────────────────────────────────────────────────

class TestTaxArithmetic:
    @pytest.mark.parametrize("fname", [
        'tally_erp9.xlsx', 'tally_prime.xlsx', 'busy_accounting.xlsx',
        'zoho_books.xlsx', 'quickbooks_india.xlsx', 'marg_erp.xlsx',
        'manual_excel.xlsx', 'csv_generic.csv',
    ])
    def test_total_tax_equals_sum_of_components(self, parser, fname):
        records = parser.parse(FIXTURES / fname)
        for r in records:
            expected = r.igst + r.cgst + r.sgst + r.cess
            assert r.total_tax == expected

    def test_intra_state_invoice_has_cgst_sgst(self, parser):
        records = parser.parse(FIXTURES / 'tally_erp9.xlsx')
        # Vendor 29AAAAC0000A1ZW (Karnataka intra-state) → CGST + SGST
        intra = next(r for r in records if r.vendor_gstin == '29AAAAC0000A1ZW')
        assert intra.cgst > Decimal('0')
        assert intra.sgst > Decimal('0')
        assert intra.igst == Decimal('0')

    def test_inter_state_invoice_has_igst(self, parser):
        records = parser.parse(FIXTURES / 'tally_erp9.xlsx')
        # Vendor 27AAAAC0000A1Z0 (Maharashtra inter-state) → IGST
        inter = next(r for r in records if r.vendor_gstin == '27AAAAC0000A1Z0')
        assert inter.igst > Decimal('0')
        assert inter.cgst == Decimal('0')
        assert inter.sgst == Decimal('0')
