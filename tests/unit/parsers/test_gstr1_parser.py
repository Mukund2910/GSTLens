"""GSTR-1 parser tests — B2B, B2BA, CDNR, CDNA, net totals, errors."""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from gst_ia_core.models.request import ErrorCode
from gst_ia_core.parsers.gstr1_parser import GSTR1Data, GSTR1ParseError, GSTR1Parser

FIXTURES = Path(__file__).parents[2] / 'fixtures' / 'gstr1'


@pytest.fixture
def parser() -> GSTR1Parser:
    return GSTR1Parser()


@pytest.fixture
def data(parser) -> GSTR1Data:
    return parser.parse_gstr1(FIXTURES / 'sample.json')


# ─── Identity fields ──────────────────────────────────────────────────────────

class TestIdentity:
    def test_gstin(self, data):
        assert data.gstin == '29AAAAC0000A1ZW'

    def test_filing_period(self, data):
        assert data.filing_period == '032024'


# ─── B2B totals ───────────────────────────────────────────────────────────────

class TestB2BTotals:
    def test_b2b_taxable_value(self, data):
        # 300000 + 100000 + 100000
        assert data.b2b_taxable_value == Decimal('500000.00')

    def test_b2b_igst(self, data):
        # 54000 + 0 + 18000
        assert data.b2b_igst == Decimal('72000.00')

    def test_b2b_cgst(self, data):
        assert data.b2b_cgst == Decimal('9000.00')

    def test_b2b_sgst(self, data):
        assert data.b2b_sgst == Decimal('9000.00')

    def test_b2b_cess_zero(self, data):
        assert data.b2b_cess == Decimal('0')

    def test_b2b_invoice_count(self, data):
        assert data.b2b_invoice_count == 3


# ─── B2BA (amendment) totals ─────────────────────────────────────────────────

class TestB2BATotals:
    def test_b2ba_taxable_value(self, data):
        assert data.b2ba_taxable_value == Decimal('20000.00')

    def test_b2ba_igst(self, data):
        assert data.b2ba_igst == Decimal('3600.00')

    def test_b2ba_cgst_zero(self, data):
        assert data.b2ba_cgst == Decimal('0')

    def test_b2ba_invoice_count(self, data):
        assert data.b2ba_invoice_count == 1


# ─── CDNR (credit/debit note) totals ─────────────────────────────────────────

class TestCDNRTotals:
    def test_cdnr_taxable_value(self, data):
        assert data.cdnr_taxable_value == Decimal('50000.00')

    def test_cdnr_igst(self, data):
        assert data.cdnr_igst == Decimal('9000.00')

    def test_cdnr_cgst_zero(self, data):
        assert data.cdnr_cgst == Decimal('0')

    def test_cdnr_count(self, data):
        assert data.cdnr_count == 1


# ─── CDNA (amendment) totals ─────────────────────────────────────────────────

class TestCDNATotals:
    def test_cdna_taxable_value(self, data):
        assert data.cdna_taxable_value == Decimal('10000.00')

    def test_cdna_igst(self, data):
        assert data.cdna_igst == Decimal('1800.00')

    def test_cdna_count(self, data):
        assert data.cdna_count == 1


# ─── Net outward totals ───────────────────────────────────────────────────────

class TestNetTotals:
    def test_net_taxable_value(self, data):
        # 500000 + 20000 - 50000 - 10000 = 460000
        assert data.net_taxable_value == Decimal('460000.00')

    def test_net_igst(self, data):
        # 72000 + 3600 - 9000 - 1800 = 64800
        assert data.net_igst == Decimal('64800.00')

    def test_net_cgst(self, data):
        assert data.net_cgst == Decimal('9000.00')

    def test_net_sgst(self, data):
        assert data.net_sgst == Decimal('9000.00')

    def test_net_cess_zero(self, data):
        assert data.net_cess == Decimal('0')


# ─── Types ───────────────────────────────────────────────────────────────────

class TestTypes:
    def test_all_amounts_are_decimal(self, data):
        for field in (
            'b2b_taxable_value', 'b2b_igst', 'b2b_cgst', 'b2b_sgst', 'b2b_cess',
            'b2ba_taxable_value', 'b2ba_igst',
            'cdnr_taxable_value', 'cdnr_igst',
            'cdna_taxable_value', 'cdna_igst',
            'net_taxable_value', 'net_igst', 'net_cgst', 'net_sgst', 'net_cess',
        ):
            assert isinstance(getattr(data, field), Decimal), f'{field} not Decimal'


# ─── parse() list wrapper ─────────────────────────────────────────────────────

class TestParseWrapper:
    def test_parse_returns_list(self, parser):
        result = parser.parse(FIXTURES / 'sample.json')
        assert isinstance(result, list)
        assert len(result) == 1

    def test_parse_element_is_gstr1data(self, parser):
        result = parser.parse(FIXTURES / 'sample.json')
        assert isinstance(result[0], GSTR1Data)


# ─── Empty sections ───────────────────────────────────────────────────────────

class TestEmptySections:
    def test_missing_b2ba_defaults_to_zero(self, parser, tmp_path):
        data = {
            'gstin': '29AAAAC0000A1ZW',
            'fp': '042024',
            'b2b': [],
        }
        p = tmp_path / 'minimal.json'
        p.write_text(json.dumps(data), encoding='utf-8')
        r = parser.parse_gstr1(p)
        assert r.b2ba_taxable_value == Decimal('0')
        assert r.cdnr_taxable_value == Decimal('0')
        assert r.net_taxable_value == Decimal('0')

    def test_missing_cdnr_defaults_to_zero(self, parser, tmp_path):
        data = {
            'gstin': '29AAAAC0000A1ZW',
            'fp': '042024',
        }
        p = tmp_path / 'no_cdnr.json'
        p.write_text(json.dumps(data), encoding='utf-8')
        r = parser.parse_gstr1(p)
        assert r.cdnr_count == 0
        assert r.cdna_count == 0


# ─── Error handling ───────────────────────────────────────────────────────────

class TestErrors:
    def test_missing_file_raises(self, parser, tmp_path):
        with pytest.raises(GSTR1ParseError) as exc_info:
            parser.parse_gstr1(tmp_path / 'nonexistent.json')
        assert exc_info.value.code == ErrorCode.GSTR1_PARSE_FAILED

    def test_invalid_json_raises(self, parser, tmp_path):
        p = tmp_path / 'bad.json'
        p.write_text('{ not valid json', encoding='utf-8')
        with pytest.raises(GSTR1ParseError) as exc_info:
            parser.parse_gstr1(p)
        assert exc_info.value.code == ErrorCode.GSTR1_PARSE_FAILED

    def test_missing_gstin_raises(self, parser, tmp_path):
        p = tmp_path / 'no_gstin.json'
        p.write_text(json.dumps({'fp': '032024', 'b2b': []}), encoding='utf-8')
        with pytest.raises(GSTR1ParseError) as exc_info:
            parser.parse_gstr1(p)
        assert exc_info.value.code == ErrorCode.GSTR1_PARSE_FAILED

    def test_utf8_bom_handled(self, parser, tmp_path):
        data = {'gstin': '29AAAAC0000A1ZW', 'fp': '032024'}
        p = tmp_path / 'bom.json'
        p.write_bytes(b'\xef\xbb\xbf' + json.dumps(data).encode('utf-8'))
        r = parser.parse_gstr1(p)
        assert r.gstin == '29AAAAC0000A1ZW'

    def test_multi_item_invoice_summed(self, parser, tmp_path):
        data = {
            'gstin': '29AAAAC0000A1ZW',
            'fp': '032024',
            'b2b': [
                {
                    'ctin': '27AAAAC0000A1Z0',
                    'inv': [
                        {
                            'inum': 'INV001',
                            'idt': '01-03-2024',
                            'val': 23600.0,
                            'pos': '27',
                            'rchrg': 'N',
                            'inv_typ': 'R',
                            'itms': [
                                {'num': 1, 'itm_det': {'rt': 18.0, 'txval': 10000.0, 'iamt': 1800.0, 'camt': 0.0, 'samt': 0.0, 'csamt': 0.0}},
                                {'num': 2, 'itm_det': {'rt': 12.0, 'txval': 10000.0, 'iamt': 1200.0, 'camt': 0.0, 'samt': 0.0, 'csamt': 0.0}},
                            ],
                        }
                    ],
                }
            ],
        }
        p = tmp_path / 'multi_item.json'
        p.write_text(json.dumps(data), encoding='utf-8')
        r = parser.parse_gstr1(p)
        assert r.b2b_taxable_value == Decimal('20000')
        assert r.b2b_igst == Decimal('3000')
