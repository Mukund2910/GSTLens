from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Optional

from dateutil import parser as dateutil_parser

# Excel's epoch (Jan 1, 1900 with the off-by-2 bug: serial 1 = 1900-01-01,
# but Python date arithmetic anchors to 1899-12-30 to get serial 1 correct)
_EXCEL_EPOCH = date(1899, 12, 30)

# Characters to strip for separator-free normalisation (Pass 2 fuzzy)
_SEPARATOR_PATTERN = re.compile(r'[\s\-/\\._,;:]+')

# Strip non-alphanumeric chars for loose comparison
_NON_ALNUM = re.compile(r'[^A-Z0-9]')


def normalise_invoice_number(raw: str) -> str:
    """Minimal normalisation for Pass 1 exact matching.

    Strips leading/trailing whitespace and uppercases. Separators preserved
    so INV-001 != INV/001 (they go to Pass 2 fuzzy).
    """
    return raw.strip().upper()


def normalise_invoice_number_fuzzy(raw: str) -> str:
    """Aggressive normalisation for Pass 2 / Pass 3 fuzzy similarity.

    Strips all separators so INV-001 and INV/001 both become INV001.
    rapidfuzz is then applied to these stripped forms.
    """
    return _NON_ALNUM.sub('', raw.strip().upper())


def normalise_date(value: Any) -> Optional[date]:
    """Parse a date from multiple representations used across Indian accounting software.

    Handles:
    - datetime.date objects (returned as-is)
    - Excel serial integers (e.g. 44927 → 2023-01-01)
    - ISO strings: 'YYYY-MM-DD'
    - Indian DD/MM/YYYY and DD-MM-YYYY
    - Named month: 'DD-MMM-YYYY', 'DD/MMM/YYYY'  (e.g. '15-Mar-2024')
    - Compact: 'YYYYMMDD'
    - Any other format dateutil can parse (dayfirst=True for Indian convention)

    Returns None if the value cannot be parsed.
    """
    if isinstance(value, date):
        return value

    # Excel serial date (openpyxl returns these as int/float for non-date cells)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        serial = int(value)
        if 1 <= serial <= 109574:  # 1900-01-01 to 2199-12-31
            return _EXCEL_EPOCH + timedelta(days=serial)
        return None

    if not isinstance(value, str):
        return None

    raw = value.strip()
    if not raw:
        return None

    # Excel serial as string (Tally sometimes exports serial as a numeric string)
    if raw.isdigit() and 1 <= int(raw) <= 109574:
        return _EXCEL_EPOCH + timedelta(days=int(raw))

    # Compact format YYYYMMDD (no separators)
    if re.match(r'^\d{8}$', raw):
        try:
            return date(int(raw[:4]), int(raw[4:6]), int(raw[6:8]))
        except ValueError:
            pass

    # Use dateutil with dayfirst=True to handle Indian DD/MM/YYYY convention
    try:
        return dateutil_parser.parse(raw, dayfirst=True).date()
    except (ValueError, OverflowError):
        return None


def strip_bom(content: bytes) -> bytes:
    """Strip UTF-8 BOM (EF BB BF) from Tally CSV exports."""
    if content.startswith(b'\xef\xbb\xbf'):
        return content[3:]
    return content


def strip_bom_str(text: str) -> str:
    """Strip BOM from already-decoded string (when opened without explicit encoding)."""
    if text.startswith('﻿'):
        return text[1:]
    return text
