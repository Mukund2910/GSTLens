"""GSTR-2B parser tests — v1/v2/v3 schemas, all 7 supply types, all 4 ITC fields."""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from gst_ia_core.models.invoice import SupplyType
from gst_ia_core.models.request import ErrorCode
from gst_ia_core.parsers.gstr2b_parser import GSTR2BParseError, GSTR2BParser

FIXTURES = Path(__file__).parents[2] / 'fixtures' / 'gstr2b'

TENANT = 'tenant_test'
JOB = 'job_test'


@pytest.fixture
def parser() -> GSTR2BParser:
    return GSTR2BParser(tenant_id=TENANT, job_id=JOB)


# ─── Schema version detection ─────────────────────────────────────────────────

class TestSchemaVersionDetection:
    def test_v1_parse_returns_records(self, parser, tmp_path):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        assert len(records) > 0

    def test_v2_parse_returns_records(self, parser, tmp_path):
        records = parser.parse(FIXTURES / 'v2_sample.json')
        assert len(records) > 0

    def test_v3_parse_returns_records(self, parser, tmp_path):
        records = parser.parse(FIXTURES / 'v3_sample.json')
        assert len(records) > 0

    def test_v1_has_no_data_wrapper(self, parser):
        raw = json.loads((FIXTURES / 'v1_sample.json').read_text())
        assert 'data' not in raw
        assert 'b2b' in raw

    def test_v2_has_data_no_docdata(self, parser):
        raw = json.loads((FIXTURES / 'v2_sample.json').read_text())
        assert 'data' in raw
        assert 'docdata' not in raw['data']

    def test_v3_has_data_docdata(self, parser):
        raw = json.loads((FIXTURES / 'v3_sample.json').read_text())
        assert 'data' in raw
        assert 'docdata' in raw['data']


# ─── All 7 supply types present across versions ───────────────────────────────

class TestSupplyTypeCoverage:
    @pytest.mark.parametrize("fixture,expected_types", [
        ('v1_sample.json', {SupplyType.B2B, SupplyType.B2BA, SupplyType.CDNR,
                            SupplyType.CDNA, SupplyType.ISD, SupplyType.IMPG,
                            SupplyType.IMPGSEZ}),
        ('v2_sample.json', {SupplyType.B2B, SupplyType.CDNR, SupplyType.ISD,
                            SupplyType.IMPG, SupplyType.IMPGSEZ}),
        ('v3_sample.json', {SupplyType.B2B, SupplyType.B2BA, SupplyType.CDNR,
                            SupplyType.CDNA, SupplyType.ISD, SupplyType.IMPG,
                            SupplyType.IMPGSEZ}),
    ])
    def test_supply_types_present(self, parser, fixture, expected_types):
        records = parser.parse(FIXTURES / fixture)
        found = {r.supply_type for r in records}
        assert expected_types <= found, f'Missing supply types: {expected_types - found}'

    def test_v1_all_seven_supply_types(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        types = {r.supply_type for r in records}
        assert types == {SupplyType.B2B, SupplyType.B2BA, SupplyType.CDNR,
                         SupplyType.CDNA, SupplyType.ISD, SupplyType.IMPG,
                         SupplyType.IMPGSEZ}


# ─── B2B parsing ─────────────────────────────────────────────────────────────

class TestB2BParsing:
    def test_b2b_source_is_gstr2b(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        b2b = [r for r in records if r.supply_type == SupplyType.B2B]
        assert all(r.source == 'gstr2b' for r in b2b)

    def test_b2b_vendor_gstin_captured(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        b2b = [r for r in records if r.supply_type == SupplyType.B2B]
        gstins = {r.vendor_gstin for r in b2b}
        assert '27BBBBB1234C1Z5' in gstins
        assert '06CCCCC5678D2Z3' in gstins

    def test_b2b_invoice_number_captured(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        inv_nums = {r.invoice_number for r in records if r.supply_type == SupplyType.B2B}
        assert 'INV/2024/0101' in inv_nums

    def test_b2b_taxable_value_is_decimal(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        for r in records:
            assert isinstance(r.taxable_value, Decimal)

    def test_b2b_igst_correct(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        inv = next(r for r in records if r.invoice_number == 'INV/2024/0101')
        assert inv.igst == Decimal('18000')

    def test_b2b_invoice_date_parsed(self, parser):
        from datetime import date
        records = parser.parse(FIXTURES / 'v1_sample.json')
        inv = next(r for r in records if r.invoice_number == 'INV/2024/0101')
        assert inv.invoice_date == date(2024, 3, 5)


# ─── ITC field mapping ────────────────────────────────────────────────────────

class TestITCFields:
    def test_itcavl_Y_maps_to_itc_available_true(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        inv = next(r for r in records if r.invoice_number == 'INV/2024/0101')
        assert inv.itc_available is True

    def test_itcavl_N_maps_to_itc_available_false(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        # INV/2024/0102 has itcavl='N'
        inv = next(r for r in records if r.invoice_number == 'INV/2024/0102')
        assert inv.itc_available is False

    def test_elgblitc_captured_as_decimal(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        inv = next(r for r in records if r.invoice_number == 'INV/2024/0101')
        assert inv.itc_eligible_amount == Decimal('18000')
        assert isinstance(inv.itc_eligible_amount, Decimal)

    def test_elgblitc_zero_when_itcavl_N(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        inv = next(r for r in records if r.invoice_number == 'INV/2024/0102')
        assert inv.itc_eligible_amount == Decimal('0')

    def test_rchrg_Y_maps_to_is_reverse_charge_true(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        inv = next(r for r in records if r.invoice_number == 'INV/2024/0102')
        assert inv.is_reverse_charge is True

    def test_rchrg_N_maps_to_is_reverse_charge_false(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        inv = next(r for r in records if r.invoice_number == 'INV/2024/0101')
        assert inv.is_reverse_charge is False

    def test_diffprcnt_none_stays_none(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        inv = next(r for r in records if r.invoice_number == 'INV/2024/0101')
        assert inv.diff_percent is None

    def test_diffprcnt_value_captured_as_decimal(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        # BTC-2024-055 has diffprcnt=1
        inv = next(r for r in records if r.invoice_number == 'BTC-2024-055')
        assert inv.diff_percent == Decimal('1')

    def test_v2_diffprcnt_2_captured(self, parser):
        records = parser.parse(FIXTURES / 'v2_sample.json')
        inv = next(r for r in records if r.invoice_number == 'INV/2024/0202')
        assert inv.diff_percent == Decimal('2')

    def test_v3_rchrg_Y_reverse_charge(self, parser):
        records = parser.parse(FIXTURES / 'v3_sample.json')
        inv = next(r for r in records if r.invoice_number == 'DD-0077')
        assert inv.is_reverse_charge is True
        assert inv.itc_available is False


# ─── B2BA parsing ─────────────────────────────────────────────────────────────

class TestB2BAParsing:
    def test_b2ba_supply_type_correct(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        b2ba = [r for r in records if r.supply_type == SupplyType.B2BA]
        assert len(b2ba) >= 1
        assert all(r.supply_type == SupplyType.B2BA for r in b2ba)

    def test_b2ba_amended_invoice_number(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        inv_nums = {r.invoice_number for r in records if r.supply_type == SupplyType.B2BA}
        assert 'INV/2024/0050A' in inv_nums


# ─── CDNR parsing ─────────────────────────────────────────────────────────────

class TestCDNRParsing:
    def test_cdnr_supply_type_correct(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        cdnr = [r for r in records if r.supply_type == SupplyType.CDNR]
        assert len(cdnr) >= 1

    def test_cdnr_note_number_as_invoice_number(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        inv_nums = {r.invoice_number for r in records if r.supply_type == SupplyType.CDNR}
        assert 'CN/2024/001' in inv_nums


# ─── CDNA parsing ─────────────────────────────────────────────────────────────

class TestCDNAParsing:
    def test_cdna_supply_type_correct(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        cdna = [r for r in records if r.supply_type == SupplyType.CDNA]
        assert len(cdna) >= 1


# ─── ISD parsing ─────────────────────────────────────────────────────────────

class TestISDParsing:
    def test_isd_supply_type_correct(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        isd = [r for r in records if r.supply_type == SupplyType.ISD]
        assert len(isd) >= 1

    def test_isd_vendor_gstin_is_distributor(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        isd = [r for r in records if r.supply_type == SupplyType.ISD]
        assert any(r.vendor_gstin == '07EEEEE3456F1Z9' for r in isd)

    def test_isd_igst_captured(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        isd = next(r for r in records if r.supply_type == SupplyType.ISD)
        assert isd.igst == Decimal('5000')

    def test_isd_itc_eligible_amount_from_elisgst(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        isd = next(r for r in records if r.supply_type == SupplyType.ISD)
        assert isd.itc_eligible_amount == Decimal('5000')

    def test_isd_is_not_reverse_charge(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        isd = [r for r in records if r.supply_type == SupplyType.ISD]
        assert all(not r.is_reverse_charge for r in isd)


# ─── IMPG parsing ─────────────────────────────────────────────────────────────

class TestIMPGParsing:
    def test_impg_supply_type_correct(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        impg = [r for r in records if r.supply_type == SupplyType.IMPG]
        assert len(impg) >= 1

    def test_impg_boe_number_as_invoice_number(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        impg = [r for r in records if r.supply_type == SupplyType.IMPG]
        assert any(r.invoice_number == '9876543' for r in impg)

    def test_impg_igst_captured(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        impg = next(r for r in records if r.supply_type == SupplyType.IMPG)
        assert impg.igst == Decimal('153000')

    def test_impg_cgst_sgst_zero(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        impg = next(r for r in records if r.supply_type == SupplyType.IMPG)
        assert impg.cgst == Decimal('0')
        assert impg.sgst == Decimal('0')

    def test_impg_itc_eligible_equals_igst(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        impg = next(r for r in records if r.supply_type == SupplyType.IMPG)
        assert impg.itc_eligible_amount == impg.igst


# ─── IMPGSEZ parsing ─────────────────────────────────────────────────────────

class TestIMPGSEZParsing:
    def test_impgsez_supply_type_correct(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        impgsez = [r for r in records if r.supply_type == SupplyType.IMPGSEZ]
        assert len(impgsez) >= 1

    def test_impgsez_vendor_gstin_is_sez_unit(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        impgsez = [r for r in records if r.supply_type == SupplyType.IMPGSEZ]
        assert any(r.vendor_gstin == '24FFFFF7890G2Z6' for r in impgsez)


# ─── raw_source_key ───────────────────────────────────────────────────────────

class TestRawSourceKey:
    def test_all_records_have_raw_source_key(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        for r in records:
            assert r.raw_source_key
            assert isinstance(r.raw_source_key, str)

    def test_raw_source_key_starts_with_raw(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        for r in records:
            assert r.raw_source_key.startswith('raw:')

    def test_raw_source_key_contains_tenant_and_job(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        for r in records:
            assert TENANT in r.raw_source_key
            assert JOB in r.raw_source_key

    def test_raw_source_keys_unique_within_file(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        keys = [r.raw_source_key for r in records]
        assert len(keys) == len(set(keys)), 'Duplicate raw_source_keys found'

    def test_different_tenant_produces_different_key(self):
        p1 = GSTR2BParser(tenant_id='tenant_A', job_id='job_1')
        p2 = GSTR2BParser(tenant_id='tenant_B', job_id='job_1')
        r1 = p1.parse(FIXTURES / 'v1_sample.json')
        r2 = p2.parse(FIXTURES / 'v1_sample.json')
        keys1 = {r.raw_source_key for r in r1}
        keys2 = {r.raw_source_key for r in r2}
        assert keys1.isdisjoint(keys2)


# ─── Decimal enforcement — no floats ─────────────────────────────────────────

class TestDecimalEnforcement:
    @pytest.mark.parametrize("fixture", ['v1_sample.json', 'v2_sample.json', 'v3_sample.json'])
    def test_all_money_fields_are_decimal(self, parser, fixture):
        records = parser.parse(FIXTURES / fixture)
        for r in records:
            assert isinstance(r.taxable_value, Decimal), f'{r.invoice_number} taxable_value is not Decimal'
            assert isinstance(r.igst, Decimal), f'{r.invoice_number} igst is not Decimal'
            assert isinstance(r.cgst, Decimal), f'{r.invoice_number} cgst is not Decimal'
            assert isinstance(r.sgst, Decimal), f'{r.invoice_number} sgst is not Decimal'
            assert isinstance(r.cess, Decimal), f'{r.invoice_number} cess is not Decimal'
            assert isinstance(r.total_tax, Decimal), f'{r.invoice_number} total_tax is not Decimal'
            assert isinstance(r.total_value, Decimal), f'{r.invoice_number} total_value is not Decimal'
            assert isinstance(r.itc_eligible_amount, Decimal)


# ─── Record count sanity checks ───────────────────────────────────────────────

class TestRecordCounts:
    def test_v1_record_count(self, parser):
        records = parser.parse(FIXTURES / 'v1_sample.json')
        # v1 has: 3 B2B (2 Alpha + 1 Beta) + 1 B2BA + 1 CDNR + 1 CDNA + 1 ISD + 1 IMPG + 1 IMPGSEZ = 9
        assert len(records) == 9

    def test_v2_record_count(self, parser):
        records = parser.parse(FIXTURES / 'v2_sample.json')
        # v2 has: 3 B2B + 0 B2BA + 1 CDNR + 0 CDNA + 1 ISD + 1 IMPG + 1 IMPGSEZ = 7
        assert len(records) == 7

    def test_v3_record_count(self, parser):
        records = parser.parse(FIXTURES / 'v3_sample.json')
        # v3 has: 3 B2B + 1 B2BA + 1 CDNR + 1 CDNA + 1 ISD + 1 IMPG + 1 IMPGSEZ = 9
        assert len(records) == 9


# ─── Error handling ───────────────────────────────────────────────────────────

class TestErrorHandling:
    def test_malformed_json_raises_parse_error(self, parser, tmp_path):
        bad = tmp_path / 'bad.json'
        bad.write_text('{not valid json')
        with pytest.raises(GSTR2BParseError) as exc_info:
            parser.parse(bad)
        assert exc_info.value.code == ErrorCode.GSTR2B_PARSE_FAILED

    def test_empty_json_object_raises_schema_unknown(self, parser, tmp_path):
        empty = tmp_path / 'empty.json'
        empty.write_text('{}')
        with pytest.raises(GSTR2BParseError) as exc_info:
            parser.parse(empty)
        assert exc_info.value.code == ErrorCode.GSTR2B_SCHEMA_VERSION_UNKNOWN

    def test_json_array_root_raises_parse_error(self, parser, tmp_path):
        arr = tmp_path / 'arr.json'
        arr.write_text('[1, 2, 3]')
        with pytest.raises(GSTR2BParseError) as exc_info:
            parser.parse(arr)
        assert exc_info.value.code == ErrorCode.GSTR2B_PARSE_FAILED

    def test_missing_file_raises_parse_error(self, parser, tmp_path):
        with pytest.raises(GSTR2BParseError) as exc_info:
            parser.parse(tmp_path / 'nonexistent.json')
        assert exc_info.value.code == ErrorCode.GSTR2B_PARSE_FAILED

    def test_empty_supply_sections_return_empty_list(self, parser, tmp_path):
        minimal = tmp_path / 'minimal.json'
        minimal.write_text(json.dumps({'b2b': [], 'b2ba': [], 'cdnr': [],
                                       'cdna': [], 'isd': [], 'impg': [],
                                       'impgsez': []}))
        records = parser.parse(minimal)
        assert records == []


# ─── V3-specific: data.docdata structure ─────────────────────────────────────

class TestV3Specific:
    def test_v3_b2b_invoice_numbers_from_docdata(self, parser):
        records = parser.parse(FIXTURES / 'v3_sample.json')
        b2b = [r for r in records if r.supply_type == SupplyType.B2B]
        nums = {r.invoice_number for r in b2b}
        assert 'INV/2024/0301' in nums
        assert 'INV/2024/0302' in nums

    def test_v3_impg_boe_number(self, parser):
        records = parser.parse(FIXTURES / 'v3_sample.json')
        impg = [r for r in records if r.supply_type == SupplyType.IMPG]
        assert any(r.invoice_number == '3334567' for r in impg)


# ─── Cross-version consistency ────────────────────────────────────────────────

class TestCrossVersionConsistency:
    @pytest.mark.parametrize("fixture", ['v1_sample.json', 'v2_sample.json', 'v3_sample.json'])
    def test_all_records_have_source_gstr2b(self, parser, fixture):
        records = parser.parse(FIXTURES / fixture)
        assert all(r.source == 'gstr2b' for r in records)

    @pytest.mark.parametrize("fixture", ['v1_sample.json', 'v2_sample.json', 'v3_sample.json'])
    def test_all_records_have_invoice_date(self, parser, fixture):
        from datetime import date
        records = parser.parse(FIXTURES / fixture)
        for r in records:
            assert isinstance(r.invoice_date, date), f'{r.invoice_number} has no date'

    @pytest.mark.parametrize("fixture", ['v1_sample.json', 'v2_sample.json', 'v3_sample.json'])
    def test_total_tax_equals_sum_of_components(self, parser, fixture):
        records = parser.parse(FIXTURES / fixture)
        for r in records:
            expected = r.igst + r.cgst + r.sgst + r.cess
            assert r.total_tax == expected, (
                f'{r.invoice_number}: total_tax={r.total_tax} != {expected}'
            )
