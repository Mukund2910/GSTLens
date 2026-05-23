"""GSTR-3B parser tests — outward supply, ITC, reverse charge, errors."""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from gst_ia_core.models.request import ErrorCode
from gst_ia_core.parsers.gstr3b_parser import GSTR3BData, GSTR3BParseError, GSTR3BParser

FIXTURES = Path(__file__).parents[2] / 'fixtures' / 'gstr3b'


@pytest.fixture
def parser() -> GSTR3BParser:
    return GSTR3BParser()


@pytest.fixture
def data(parser) -> GSTR3BData:
    return parser.parse_gstr3b(FIXTURES / 'sample.json')


# ─── Identity fields ──────────────────────────────────────────────────────────

class TestIdentity:
    def test_gstin(self, data):
        assert data.gstin == '29AAAAC0000A1ZW'

    def test_ret_period(self, data):
        assert data.ret_period == '032024'


# ─── Outward supply totals (Table 3.1) ───────────────────────────────────────

class TestOutwardSupply:
    def test_outward_taxable_value(self, data):
        assert data.outward_taxable_value == Decimal('462000.00')

    def test_outward_igst(self, data):
        assert data.outward_igst == Decimal('65880.00')

    def test_outward_cgst(self, data):
        assert data.outward_cgst == Decimal('9180.00')

    def test_outward_sgst(self, data):
        assert data.outward_sgst == Decimal('9180.00')

    def test_outward_cess_zero(self, data):
        assert data.outward_cess == Decimal('0')

    def test_zero_rated_taxable(self, data):
        assert data.zero_rated_taxable == Decimal('0')

    def test_zero_rated_igst(self, data):
        assert data.zero_rated_igst == Decimal('0')

    def test_nil_exempt_taxable(self, data):
        assert data.nil_exempt_taxable == Decimal('0')

    def test_inward_rcm_zero(self, data):
        assert data.inward_rcm_taxable == Decimal('0')
        assert data.inward_rcm_igst == Decimal('0')


# ─── ITC (Table 4) ───────────────────────────────────────────────────────────

class TestITC:
    def test_itc_igst(self, data):
        assert data.itc_igst == Decimal('45000.00')

    def test_itc_cgst(self, data):
        assert data.itc_cgst == Decimal('9000.00')

    def test_itc_sgst(self, data):
        assert data.itc_sgst == Decimal('9000.00')

    def test_itc_cess_zero(self, data):
        assert data.itc_cess == Decimal('0')

    def test_itc_reversed_zero(self, data):
        assert data.itc_reversed_igst == Decimal('0')
        assert data.itc_reversed_cgst == Decimal('0')
        assert data.itc_reversed_sgst == Decimal('0')

    def test_net_itc_igst(self, data):
        # 45000 - 0 = 45000
        assert data.net_itc_igst == Decimal('45000.00')

    def test_net_itc_cgst(self, data):
        assert data.net_itc_cgst == Decimal('9000.00')

    def test_net_itc_sgst(self, data):
        assert data.net_itc_sgst == Decimal('9000.00')

    def test_net_itc_equals_available_minus_reversed(self, data):
        assert data.net_itc_igst == data.itc_igst - data.itc_reversed_igst
        assert data.net_itc_cgst == data.itc_cgst - data.itc_reversed_cgst
        assert data.net_itc_sgst == data.itc_sgst - data.itc_reversed_sgst


# ─── Types ───────────────────────────────────────────────────────────────────

class TestTypes:
    def test_all_amounts_are_decimal(self, data):
        for field in (
            'outward_taxable_value', 'outward_igst', 'outward_cgst', 'outward_sgst',
            'zero_rated_taxable', 'nil_exempt_taxable',
            'inward_rcm_taxable', 'inward_rcm_igst',
            'itc_igst', 'itc_cgst', 'itc_sgst', 'itc_cess',
            'itc_reversed_igst', 'net_itc_igst', 'net_itc_cgst', 'net_itc_sgst',
        ):
            assert isinstance(getattr(data, field), Decimal), f'{field} not Decimal'


# ─── parse() list wrapper ─────────────────────────────────────────────────────

class TestParseWrapper:
    def test_parse_returns_list(self, parser):
        result = parser.parse(FIXTURES / 'sample.json')
        assert isinstance(result, list)
        assert len(result) == 1

    def test_parse_element_is_gstr3bdata(self, parser):
        result = parser.parse(FIXTURES / 'sample.json')
        assert isinstance(result[0], GSTR3BData)


# ─── Reverse charge fixture ───────────────────────────────────────────────────

class TestReverseCharge:
    def test_rcm_values_extracted(self, parser, tmp_path):
        data = {
            'gstin': '29AAAAC0000A1ZW',
            'ret_period': '032024',
            'sup_details': {
                'osup_det': {'txval': 100000.0, 'iamt': 18000.0, 'camt': 0.0, 'samt': 0.0, 'csamt': 0.0},
                'isup_rev': {'txval': 50000.0, 'iamt': 9000.0, 'camt': 0.0, 'samt': 0.0, 'csamt': 0.0},
                'osup_zero': {'txval': 0.0, 'iamt': 0.0, 'csamt': 0.0},
                'osup_nil_exmp': {'txval': 0.0},
                'osup_nongst': {'txval': 0.0},
            },
            'itc_elg': {
                'itc_avl': {},
                'itc_rev': {},
            },
        }
        p = tmp_path / 'rcm.json'
        p.write_text(json.dumps(data), encoding='utf-8')
        r = parser.parse_gstr3b(p)
        assert r.inward_rcm_taxable == Decimal('50000')
        assert r.inward_rcm_igst == Decimal('9000')


# ─── ITC reversal fixture ─────────────────────────────────────────────────────

class TestITCReversal:
    def test_itc_reversal_reduces_net(self, parser, tmp_path):
        data = {
            'gstin': '29AAAAC0000A1ZW',
            'ret_period': '042024',
            'sup_details': {
                'osup_det': {'txval': 0.0, 'iamt': 0.0, 'camt': 0.0, 'samt': 0.0, 'csamt': 0.0},
                'isup_rev': {'txval': 0.0, 'iamt': 0.0, 'camt': 0.0, 'samt': 0.0, 'csamt': 0.0},
                'osup_zero': {'txval': 0.0, 'iamt': 0.0, 'csamt': 0.0},
                'osup_nil_exmp': {'txval': 0.0},
                'osup_nongst': {'txval': 0.0},
            },
            'itc_elg': {
                'itc_avl': {
                    'isrc_other': {'iamt': 30000.0, 'camt': 5000.0, 'samt': 5000.0, 'csamt': 0.0},
                },
                'itc_rev': {
                    'isrc_oth': {'iamt': 5000.0, 'camt': 1000.0, 'samt': 1000.0, 'csamt': 0.0},
                },
            },
        }
        p = tmp_path / 'reversal.json'
        p.write_text(json.dumps(data), encoding='utf-8')
        r = parser.parse_gstr3b(p)
        assert r.itc_igst == Decimal('30000')
        assert r.itc_reversed_igst == Decimal('5000')
        assert r.net_itc_igst == Decimal('25000')
        assert r.net_itc_cgst == Decimal('4000')


# ─── Empty itc_elg handling ───────────────────────────────────────────────────

class TestEmptyITC:
    def test_missing_itc_elg_defaults_to_zero(self, parser, tmp_path):
        data = {
            'gstin': '29AAAAC0000A1ZW',
            'ret_period': '032024',
            'sup_details': {
                'osup_det': {'txval': 100000.0, 'iamt': 18000.0, 'camt': 0.0, 'samt': 0.0, 'csamt': 0.0},
            },
        }
        p = tmp_path / 'no_itc.json'
        p.write_text(json.dumps(data), encoding='utf-8')
        r = parser.parse_gstr3b(p)
        assert r.itc_igst == Decimal('0')
        assert r.net_itc_igst == Decimal('0')


# ─── Error handling ───────────────────────────────────────────────────────────

class TestErrors:
    def test_missing_file_raises(self, parser, tmp_path):
        with pytest.raises(GSTR3BParseError) as exc_info:
            parser.parse_gstr3b(tmp_path / 'nonexistent.json')
        assert exc_info.value.code == ErrorCode.GSTR3B_PARSE_FAILED

    def test_invalid_json_raises(self, parser, tmp_path):
        p = tmp_path / 'bad.json'
        p.write_text('not json {{', encoding='utf-8')
        with pytest.raises(GSTR3BParseError) as exc_info:
            parser.parse_gstr3b(p)
        assert exc_info.value.code == ErrorCode.GSTR3B_PARSE_FAILED

    def test_missing_gstin_raises(self, parser, tmp_path):
        p = tmp_path / 'no_gstin.json'
        p.write_text(json.dumps({'ret_period': '032024'}), encoding='utf-8')
        with pytest.raises(GSTR3BParseError) as exc_info:
            parser.parse_gstr3b(p)
        assert exc_info.value.code == ErrorCode.GSTR3B_PARSE_FAILED

    def test_utf8_bom_handled(self, parser, tmp_path):
        data = {'gstin': '29AAAAC0000A1ZW', 'ret_period': '032024'}
        p = tmp_path / 'bom.json'
        p.write_bytes(b'\xef\xbb\xbf' + json.dumps(data).encode('utf-8'))
        r = parser.parse_gstr3b(p)
        assert r.gstin == '29AAAAC0000A1ZW'


# ─── Cross-validation: GSTR-1 vs GSTR-3B discrepancy ────────────────────────

class TestCrossValidation:
    def test_gstr1_3b_taxable_discrepancy(self, parser):
        """GSTR-3B reports 462000 taxable while GSTR-1 net is 460000 — 2000 gap."""
        from gst_ia_core.parsers.gstr1_parser import GSTR1Parser
        gstr1_data = GSTR1Parser().parse_gstr1(
            Path(__file__).parents[2] / 'fixtures' / 'gstr1' / 'sample.json'
        )
        gstr3b_data = parser.parse_gstr3b(FIXTURES / 'sample.json')
        discrepancy = gstr3b_data.outward_taxable_value - gstr1_data.net_taxable_value
        assert discrepancy == Decimal('2000.00')
