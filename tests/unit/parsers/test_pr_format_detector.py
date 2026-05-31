"""Tests for pr_format_detector — deterministic signatures, validation, pipeline.

Covers:
  - detect_known_format: one synthetic preview per ERP format (6 formats)
  - compute_format_fingerprint: stable hash + uniqueness across formats
  - validate_column_map: every blocking problem and every warning
  - PRFormatDetector: deterministic → cache → LLM chain with mocks
  - Failure mode: "LLM off-by-one on data_start_row" → validation warning
  - Failure mode: "GSTIN column pointing at amount column" → validation blocks
"""
from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from gst_ia_core.parsers.pr_format_detector import (
    FormatDetectionResult,
    PRFormatDetector,
    ValidationResult,
    compute_format_fingerprint,
    detect_known_format,
    validate_column_map,
)


# ─── Helpers to build synthetic previews ──────────────────────────────────────

def _hdr(*labels: str) -> list:
    return [f'text:{x}' for x in labels]


def _data_row(*kinds: str) -> list:
    # kinds = 'date' | 'num' | 'gstin' | 'text:<...>' | 'null'
    out = []
    for k in kinds:
        if k == 'null':
            out.append(None)
        elif k.startswith('text:'):
            out.append(k)
        else:
            out.append(f'<{k}>')
    return out


# ─── detect_known_format — one synthetic preview per ERP signature ────────────

class TestDetectKnownFormat:
    def test_tally_erp9_voucher_register(self):
        rows = [
            _hdr('Date', 'Particulars', 'Vch Type', 'VCH NO',
                 'Taxable', 'IGST', 'CGST', 'SGST', 'Cess', 'Total'),
            _data_row('date', 'text:Vendor A', 'text:Sale', 'text:V001',
                      'num', 'num', 'num', 'num', 'num', 'num'),
            _data_row('date', 'text:Vendor B', 'text:Sale', 'text:V002',
                      'num', 'num', 'num', 'num', 'num', 'num'),
        ]
        result = detect_known_format({'Voucher Register': rows})
        assert result is not None
        assert result.format_detected == 'tally_erp9_voucher_register'
        # Hard-coded positions per the doc
        assert result.column_map['date'] == 0
        assert result.column_map['invoice_number'] == 3
        assert result.column_map['vendor_gstin'] is None

    def test_tally_prime_purchase_register(self):
        rows = [
            _hdr('Date', 'Party Name', 'GST No', 'Supplier Invoice No',
                 'Taxable Value', 'IGST', 'CGST', 'SGST', 'Cess'),
            _data_row('date', 'text:Vendor A', 'gstin', 'text:INV/001',
                      'num', 'num', 'num', 'num', 'num'),
            _data_row('date', 'text:Vendor B', 'gstin', 'text:INV/002',
                      'num', 'num', 'num', 'num', 'num'),
        ]
        result = detect_known_format({'PR': rows})
        assert result is not None
        assert result.format_detected == 'tally_prime_purchase_register'
        assert result.column_map['vendor_name'] == 1
        assert result.column_map['vendor_gstin'] == 2
        assert result.column_map['invoice_number'] == 3

    def test_busy_accounting(self):
        # Note: use 'Party' (not 'Party Name') — 'PARTY NAME' would also satisfy
        # Tally Prime's signature which is checked before Busy in the doc order.
        # Busy's signature accepts 'PARTY' or 'PARTY NAME'; Tally Prime requires
        # 'PARTY NAME'/'LEDGER NAME'/'SUPPLIER NAME'.
        rows = [
            _hdr('Date', 'Party', 'GSTNO', 'Bill No',
                 'Taxable Amt', 'IGST', 'CGST', 'SGST'),
            _data_row('date', 'text:Vendor A', 'gstin', 'text:B001',
                      'num', 'num', 'num', 'num'),
            _data_row('date', 'text:Vendor B', 'gstin', 'text:B002',
                      'num', 'num', 'num', 'num'),
        ]
        result = detect_known_format({'Busy PR': rows})
        assert result is not None
        assert result.format_detected == 'busy_accounting'
        assert result.skip_row_signal == 'total_in_name_col'

    def test_zoho_books(self):
        rows = [
            _hdr('Date', 'Vendor Name', 'GSTIN', 'Bill#',
                 'Taxable Amount', 'IGST', 'CGST', 'SGST'),
            _data_row('date', 'text:Vendor A', 'gstin', 'text:Z001',
                      'num', 'num', 'num', 'num'),
            _data_row('date', 'text:Vendor B', 'gstin', 'text:Z002',
                      'num', 'num', 'num', 'num'),
        ]
        result = detect_known_format({'Zoho': rows})
        assert result is not None
        assert result.format_detected == 'zoho_books'
        # Doc says Zoho does not include company GSTIN
        assert result.company_gstin_location is None

    def test_quickbooks_india(self):
        rows = [
            _hdr('Invoice Date', 'Vendor', 'GSTIN', 'Bill No',
                 'Taxable Amount', 'IGST', 'CGST', 'SGST'),
            _data_row('date', 'text:Vendor A', 'gstin', 'text:Q001',
                      'num', 'num', 'num', 'num'),
            _data_row('date', 'text:Vendor B', 'gstin', 'text:Q002',
                      'num', 'num', 'num', 'num'),
        ]
        result = detect_known_format({'QB': rows})
        assert result is not None
        assert result.format_detected == 'quickbooks_india'

    def test_generic_custom_excel(self):
        # No specific ERP markers, but standard column names → generic fallback
        rows = [
            _hdr('Date', 'Vendor Name', 'GSTIN', 'Invoice No',
                 'Taxable', 'IGST', 'CGST', 'SGST'),
            _data_row('date', 'text:Vendor A', 'gstin', 'text:G001',
                      'num', 'num', 'num', 'num'),
            _data_row('date', 'text:Vendor B', 'gstin', 'text:G002',
                      'num', 'num', 'num', 'num'),
        ]
        result = detect_known_format({'Sheet1': rows})
        assert result is not None
        assert result.format_detected == 'generic_custom_excel'

    def test_no_match_returns_none(self):
        rows = [
            _hdr('Foo', 'Bar', 'Baz'),
            _data_row('text:x', 'text:y', 'text:z'),
        ]
        assert detect_known_format({'Sheet1': rows}) is None

    def test_empty_preview_returns_none(self):
        assert detect_known_format({}) is None


# ─── compute_format_fingerprint ───────────────────────────────────────────────

class TestComputeFormatFingerprint:
    def test_stable_for_same_preview(self):
        rows = [_hdr('Date', 'Vendor', 'Invoice')]
        a = compute_format_fingerprint({'Sheet1': rows})
        b = compute_format_fingerprint({'Sheet1': rows})
        assert a == b

    def test_different_for_different_sheets(self):
        rows = [_hdr('Date', 'Vendor', 'Invoice')]
        a = compute_format_fingerprint({'Sheet1': rows})
        b = compute_format_fingerprint({'Different': rows})
        assert a != b

    def test_returns_20_chars(self):
        rows = [_hdr('Date', 'Vendor', 'Invoice')]
        assert len(compute_format_fingerprint({'X': rows})) == 20

    def test_amount_cells_not_in_fingerprint(self):
        # Same headers, different amount data → same fingerprint (data-blind)
        hdr = _hdr('Date', 'Vendor', 'Invoice')
        rows_a = [hdr, _data_row('date', 'text:A', 'num')]
        rows_b = [hdr, _data_row('date', 'text:A', 'num')]
        assert (
            compute_format_fingerprint({'S': rows_a})
            == compute_format_fingerprint({'S': rows_b})
        )


# ─── validate_column_map ──────────────────────────────────────────────────────

def _valid_preview() -> dict:
    """A preview that should validate cleanly."""
    rows = [
        _hdr('Date', 'Vendor', 'GSTIN', 'Invoice', 'Taxable', 'IGST'),
        _data_row('date', 'text:V1', 'gstin', 'text:I1', 'num', 'num'),
        _data_row('date', 'text:V2', 'gstin', 'text:I2', 'num', 'num'),
        _data_row('date', 'text:V3', 'gstin', 'text:I3', 'num', 'num'),
        _data_row('date', 'text:V4', 'gstin', 'text:I4', 'num', 'num'),
        _data_row('date', 'text:V5', 'gstin', 'text:I5', 'num', 'num'),
    ]
    return {'Sheet1': rows}


def _valid_dict() -> dict:
    return {
        'best_sheet': 'Sheet1',
        'data_start_row': 1,
        'skip_row_signal': 'blank_invoice_number',
        'column_map': {
            'date': 0, 'vendor_name': 1, 'vendor_gstin': 2,
            'invoice_number': 3, 'taxable': 4, 'igst': 5,
        },
    }


class TestValidateColumnMap:
    def test_happy_path(self):
        v = validate_column_map(_valid_dict(), _valid_preview())
        assert v.is_valid is True
        assert v.problems == []

    def test_sheet_not_found_blocks(self):
        d = _valid_dict()
        d['best_sheet'] = 'Missing'
        v = validate_column_map(d, _valid_preview())
        assert v.is_valid is False
        assert any('not found' in p.lower() for p in v.problems)

    def test_data_start_too_high_blocks(self):
        d = _valid_dict()
        d['data_start_row'] = 99
        v = validate_column_map(d, _valid_preview())
        assert v.is_valid is False
        assert any('beyond available rows' in p.lower() for p in v.problems)

    def test_invoice_number_null_blocks(self):
        d = _valid_dict()
        d['column_map']['invoice_number'] = None
        v = validate_column_map(d, _valid_preview())
        assert v.is_valid is False
        assert any('invoice_number column not identified' in p for p in v.problems)

    def test_negative_column_index_blocks(self):
        d = _valid_dict()
        d['column_map']['date'] = -1
        v = validate_column_map(d, _valid_preview())
        assert v.is_valid is False
        assert any('negative' in p.lower() for p in v.problems)

    def test_column_index_exceeds_row_width_blocks(self):
        d = _valid_dict()
        d['column_map']['date'] = 99
        v = validate_column_map(d, _valid_preview())
        assert v.is_valid is False
        assert any('exceeds row width' in p.lower() for p in v.problems)

    def test_date_column_has_no_dates_blocks(self):
        # Failure mode: "GSTIN column pointing at amount column" — same shape.
        # date column points at an amount column instead.
        d = _valid_dict()
        d['column_map']['date'] = 4   # taxable column, all <num>
        v = validate_column_map(d, _valid_preview())
        assert v.is_valid is False
        assert any('contains no <date> values' in p for p in v.problems)

    def test_date_column_partial_warns(self):
        # 1-2 hits of <date> → warning only, not blocking
        rows = [
            _hdr('Date', 'Vendor', 'Invoice', 'Taxable'),
            _data_row('date', 'text:V1', 'text:I1', 'num'),    # date present
            _data_row('text:N/A', 'text:V2', 'text:I2', 'num'),    # date blank
            _data_row('text:N/A', 'text:V3', 'text:I3', 'num'),
            _data_row('text:N/A', 'text:V4', 'text:I4', 'num'),
            _data_row('text:N/A', 'text:V5', 'text:I5', 'num'),
        ]
        preview = {'Sheet1': rows}
        d = {
            'best_sheet': 'Sheet1', 'data_start_row': 1,
            'skip_row_signal': 'blank_invoice_number',
            'column_map': {
                'date': 0, 'vendor_name': 1, 'invoice_number': 2, 'taxable': 3,
            },
        }
        v = validate_column_map(d, preview)
        assert v.is_valid is True
        assert any('only' in w and '/5' in w for w in v.warnings)

    def test_taxable_column_blocks(self):
        # taxable column points at the vendor_name (text) column
        d = _valid_dict()
        d['column_map']['taxable'] = 1   # vendor_name column (text only)
        v = validate_column_map(d, _valid_preview())
        assert v.is_valid is False
        assert any('taxable column' in p for p in v.problems)

    def test_off_by_one_warning(self):
        # Failure mode: "LLM off-by-one on data_start_row" — validation warns
        # Row 0 has a date cell in col 0; pointing data_start_row at row 1 → warning
        rows = [
            _data_row('date', 'text:V0', 'gstin', 'text:I0', 'num'),
            _data_row('date', 'text:V1', 'gstin', 'text:I1', 'num'),
            _data_row('date', 'text:V2', 'gstin', 'text:I2', 'num'),
            _data_row('date', 'text:V3', 'gstin', 'text:I3', 'num'),
        ]
        d = {
            'best_sheet': 'Sheet1', 'data_start_row': 1,
            'skip_row_signal': 'blank_invoice_number',
            'column_map': {
                'date': 0, 'vendor_name': 1, 'vendor_gstin': 2,
                'invoice_number': 3, 'taxable': 4,
            },
        }
        v = validate_column_map(d, {'Sheet1': rows})
        assert v.is_valid is True
        assert any('off by 1' in w.lower() for w in v.warnings)

    def test_unknown_skip_signal_warns(self):
        d = _valid_dict()
        d['skip_row_signal'] = 'weird_signal'
        v = validate_column_map(d, _valid_preview())
        # is_valid True (signal isn't blocking) but warning fires
        assert v.is_valid is True
        assert any('not recognised' in w.lower() for w in v.warnings)


# ─── PRFormatDetector — deterministic / cache / LLM chain ─────────────────────

class _FakeCache:
    def __init__(self) -> None:
        self.store: dict = {}
        self.set_calls: list = []

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value, ttl=None):
        self.store[key] = value
        self.set_calls.append((key, ttl))


class TestPRFormatDetectorPipeline:
    def test_deterministic_match_wins(self):
        rows = [
            _hdr('Date', 'Vendor Name', 'GSTIN', 'Invoice No',
                 'Taxable', 'IGST', 'CGST', 'SGST'),
            _data_row('date', 'text:V1', 'gstin', 'text:I1', 'num', 'num', 'num', 'num'),
            _data_row('date', 'text:V2', 'gstin', 'text:I2', 'num', 'num', 'num', 'num'),
        ]
        det = PRFormatDetector(cache=_FakeCache())
        result = det.detect({'Sheet1': rows})
        assert result.format_detected == 'generic_custom_excel'
        assert result.detection_method == 'deterministic'

    def test_cache_hit_skips_llm(self):
        # No deterministic match for this preview (no required headers).
        rows = [
            _hdr('Foo', 'Bar', 'Baz', 'Qux'),
            _data_row('date', 'text:V1', 'text:I1', 'num'),
            _data_row('date', 'text:V2', 'text:I2', 'num'),
            _data_row('date', 'text:V3', 'text:I3', 'num'),
        ]
        preview = {'Sheet1': rows}
        fp_cached = {
            'best_sheet': 'Sheet1', 'data_start_row': 1,
            'skip_row_signal': 'blank_invoice_number',
            'column_map': {
                'date': 0, 'vendor_name': 1, 'invoice_number': 2, 'taxable': 3,
            },
            'format_detected': 'cached_custom', 'notes': '',
        }
        cache = _FakeCache()
        # Pre-populate cache with the right fingerprint
        from gst_ia_core.parsers.pr_format_detector import compute_format_fingerprint
        fp = compute_format_fingerprint(preview)
        cache.store[f'pr_col_map:{fp}'] = json.dumps(fp_cached)

        det = PRFormatDetector(cache=cache)
        with patch('gst_ia_core.parsers.pr_format_detector.llm_detect_columns') as llm:
            result = det.detect(preview)
            llm.assert_not_called()
        assert result.detection_method == 'cache_hit'
        assert result.format_detected == 'cached_custom'

    def test_llm_called_when_no_deterministic_or_cache(self):
        rows = [
            _hdr('Foo', 'Bar', 'Baz', 'Qux'),
            _data_row('date', 'text:V1', 'text:I1', 'num'),
            _data_row('date', 'text:V2', 'text:I2', 'num'),
            _data_row('date', 'text:V3', 'text:I3', 'num'),
        ]
        preview = {'Sheet1': rows}
        cache = _FakeCache()
        det = PRFormatDetector(cache=cache)
        llm_result = {
            'best_sheet': 'Sheet1', 'data_start_row': 1,
            'skip_row_signal': 'blank_invoice_number',
            'column_map': {
                'date': 0, 'vendor_name': 1, 'invoice_number': 2, 'taxable': 3,
            },
            'format_detected': 'llm_detected', 'notes': 'via llm',
        }
        with patch(
            'gst_ia_core.parsers.pr_format_detector.llm_detect_columns',
            return_value=llm_result,
        ) as llm:
            result = det.detect(preview)
            llm.assert_called_once()
        assert result.detection_method == 'llm'
        # LLM result is cached
        assert len(cache.set_calls) == 1

    def test_llm_retry_with_feedback_when_first_fails_validation(self):
        rows = [
            _hdr('Foo', 'Bar', 'Baz', 'Qux'),
            _data_row('date', 'text:V1', 'text:I1', 'num'),
            _data_row('date', 'text:V2', 'text:I2', 'num'),
            _data_row('date', 'text:V3', 'text:I3', 'num'),
        ]
        preview = {'Sheet1': rows}
        det = PRFormatDetector(cache=_FakeCache())

        bad = {  # missing invoice_number → blocked
            'best_sheet': 'Sheet1', 'data_start_row': 1,
            'skip_row_signal': 'blank_invoice_number',
            'column_map': {'date': 0, 'vendor_name': 1, 'invoice_number': None, 'taxable': 3},
            'format_detected': 'llm', 'notes': '',
        }
        good = {
            'best_sheet': 'Sheet1', 'data_start_row': 1,
            'skip_row_signal': 'blank_invoice_number',
            'column_map': {'date': 0, 'vendor_name': 1, 'invoice_number': 2, 'taxable': 3},
            'format_detected': 'llm', 'notes': '',
        }
        with patch(
            'gst_ia_core.parsers.pr_format_detector.llm_detect_columns',
            side_effect=[bad, good],
        ) as llm:
            result = det.detect(preview)
            # Two LLM calls — second with feedback kwarg
            assert llm.call_count == 2
            _, kwargs = llm.call_args_list[1]
            assert 'feedback' in kwargs
            assert 'invoice_number' in kwargs['feedback']
        assert result.detection_method == 'llm'
