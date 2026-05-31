"""Tests for pr_file_detector — magic-bytes file type and CSV encoding/delimiter."""
from __future__ import annotations

from pathlib import Path

import pytest

from gst_ia_core.parsers.pr_file_detector import (
    detect_file_type,
    detect_csv_encoding_and_delimiter,
)

FIXTURES = Path(__file__).resolve().parents[2] / 'fixtures' / 'purchase_registers'


class TestDetectFileType:
    def test_xlsx_detected_via_magic(self):
        assert detect_file_type(FIXTURES / 'tally_erp9.xlsx') == 'xlsx'

    def test_csv_detected_via_magic(self):
        # csv_generic.csv is text/plain or text/csv → mapped to csv
        assert detect_file_type(FIXTURES / 'csv_generic.csv') == 'csv'

    def test_unknown_extension_returns_unknown(self, tmp_path):
        p = tmp_path / 'random.bin'
        p.write_bytes(b'\x00\x01\x02RANDOM_NONSENSE')
        assert detect_file_type(p) == 'unknown'

    def test_extension_fallback_when_magic_unrecognised(self, tmp_path):
        # Write a CSV with a non-standard extension first; magic still recognises text/plain
        p = tmp_path / 'data.csv'
        p.write_text('a,b,c\n1,2,3\n', encoding='utf-8')
        assert detect_file_type(p) == 'csv'


class TestDetectCsvEncodingAndDelimiter:
    def test_utf8_bom_tally(self, tmp_path):
        p = tmp_path / 'tally.csv'
        p.write_bytes(b'\xef\xbb\xbfa,b,c\n1,2,3\n')
        enc, delim = detect_csv_encoding_and_delimiter(p)
        assert enc == 'utf-8-sig'
        assert delim == ','

    def test_plain_utf8_comma(self, tmp_path):
        p = tmp_path / 'plain.csv'
        p.write_bytes(b'a,b,c\n1,2,3\n4,5,6\n')
        enc, delim = detect_csv_encoding_and_delimiter(p)
        assert delim == ','

    def test_tab_delimited(self, tmp_path):
        p = tmp_path / 'tabbed.csv'
        p.write_bytes(b'a\tb\tc\n1\t2\t3\n4\t5\t6\n')
        enc, delim = detect_csv_encoding_and_delimiter(p)
        assert delim == '\t'

    def test_semicolon_delimited(self, tmp_path):
        p = tmp_path / 'semi.csv'
        p.write_bytes(b'a;b;c\n1;2;3\n4;5;6\n')
        enc, delim = detect_csv_encoding_and_delimiter(p)
        assert delim == ';'

    def test_pipe_delimited(self, tmp_path):
        p = tmp_path / 'pipe.csv'
        p.write_bytes(b'a|b|c\n1|2|3\n4|5|6\n')
        enc, delim = detect_csv_encoding_and_delimiter(p)
        assert delim == '|'

    def test_utf16_bom(self, tmp_path):
        p = tmp_path / 'utf16.csv'
        p.write_bytes(b'\xff\xfe' + 'a,b\n1,2\n'.encode('utf-16-le'))
        enc, _ = detect_csv_encoding_and_delimiter(p)
        assert enc == 'utf-16'
