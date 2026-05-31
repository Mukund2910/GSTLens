"""File type and CSV encoding/delimiter detection for the PR pipeline.

Per PR_Parsing_Production_Logic.md:
  - Stage 1.1: detect_file_type uses magic bytes; extension is only a fallback.
  - Stage 1.2: detect_csv_encoding_and_delimiter handles UTF-8 BOM (Tally),
    UTF-16 BOM, chardet detection, and delimiter sniffing across ',\\t|;'.
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Tuple

import chardet

try:
    import magic   # python-magic; on Windows backed by python-magic-bin
    _MAGIC_AVAILABLE = True
except Exception:  # ImportError or libmagic missing
    magic = None  # type: ignore[assignment]
    _MAGIC_AVAILABLE = False


_MIME_MAP = {
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'xlsx',
    'application/vnd.ms-excel': 'xls',
    'text/csv': 'csv',
    'text/plain': 'csv',       # some CSV files report as text/plain
    'application/vnd.oasis.opendocument.spreadsheet': 'ods',
}

_EXT_MAP = {'.xlsx': 'xlsx', '.xls': 'xls', '.csv': 'csv', '.ods': 'ods'}


def detect_file_type(file_path) -> str:
    """Return 'xlsx' | 'xls' | 'csv' | 'ods' | 'unknown' based on magic bytes.

    Falls back to file extension if libmagic is unavailable or fails.
    Never trusts the extension first (Stage 1.1).
    """
    path = Path(file_path)

    if _MAGIC_AVAILABLE:
        try:
            mime = magic.from_file(str(path), mime=True)
            detected = _MIME_MAP.get(mime)
            if detected:
                return detected
        except Exception:
            pass  # fall through to extension fallback

    return _EXT_MAP.get(path.suffix.lower(), 'unknown')


def detect_csv_encoding_and_delimiter(file_path) -> Tuple[str, str]:
    """Return (encoding, delimiter) for a CSV file.

    Handles UTF-8 BOM (Tally always exports this), UTF-16 BOM, and falls back
    to chardet. Delimiter detected via csv.Sniffer over ',\\t|;'.
    """
    raw = Path(file_path).read_bytes()

    # UTF-8 BOM — Tally always exports this
    if raw.startswith(b'\xef\xbb\xbf'):
        return 'utf-8-sig', _detect_delimiter(raw[3:].decode('utf-8', errors='replace'))

    # UTF-16 BOM
    if raw.startswith(b'\xff\xfe') or raw.startswith(b'\xfe\xff'):
        return 'utf-16', _detect_delimiter(raw.decode('utf-16', errors='replace'))

    # Use chardet for everything else
    result = chardet.detect(raw[:10000])
    encoding = result.get('encoding') or 'utf-8'
    try:
        text = raw.decode(encoding, errors='replace')
    except (LookupError, UnicodeDecodeError):
        text = raw.decode('utf-8', errors='replace')
        encoding = 'utf-8'

    return encoding, _detect_delimiter(text)


def _detect_delimiter(text: str) -> str:
    """Sniff delimiter from first 2048 chars; fall back to occurrence count."""
    sample = text[:2048]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=',\t|;')
        return dialect.delimiter
    except csv.Error:
        counts = {
            ',':  sample.count(','),
            '\t': sample.count('\t'),
            '|':  sample.count('|'),
            ';':  sample.count(';'),
        }
        # max picks the first key on ties; comma is first → sensible default
        return max(counts, key=counts.get)
