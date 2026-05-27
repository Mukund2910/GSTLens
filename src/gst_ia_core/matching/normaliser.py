from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Optional

from dateutil import parser as dateutil_parser

# Excel's epoch (Jan 1, 1900 with the off-by-2 bug: serial 1 = 1900-01-01,
# but Python date arithmetic anchors to 1899-12-30 to get serial 1 correct)
_EXCEL_EPOCH = date(1899, 12, 30)

# Strip non-alphanumeric chars for loose comparison
_NON_ALNUM = re.compile(r'[^A-Z0-9]')

# Company legal suffixes to remove before vendor name comparison
_COMPANY_SUFFIX = re.compile(
    r'\b(?:PVT\.?\s*LTD\.?|PRIVATE\s+LIMITED|PUBLIC\s+LIMITED|LIMITED|LTD\.?'
    r'|CORPORATION|CORP\.?|INC\.?|LLC|LLP|ENTERPRISES?|TRADING'
    r'|TRADERS?|INDUSTRIES|INDUSTRY|SOLUTIONS?|SERVICES?|WORKS?'
    r'|BROTHERS?|BROS?\.?)\b',
    re.IGNORECASE,
)


def normalise_invoice_number(raw: str) -> str:
    """Pass 1 normalisation — strip separators AND uppercase.

    PT/36/26-27 and PT/36/2026-27 both become PT362627 (then fuzzy handles
    the year-shortening gap in Pass 2). Leading zeros stripped so INV001=INV1.
    """
    stripped = _NON_ALNUM.sub('', raw.strip().upper())
    # Strip leading zeros only from trailing numeric segment
    return re.sub(r'(?<=[A-Z])0+(?=[1-9])', '', stripped) if stripped else stripped


def normalise_invoice_number_fuzzy(raw: str) -> str:
    """Alias kept for callers — same as normalise_invoice_number now."""
    return normalise_invoice_number(raw)


def normalise_vendor_name(raw: str) -> str:
    """Strip company suffixes, punctuation, extra whitespace; uppercase.

    Used for Pass 3 vendor-name fallback when PR has no valid GSTIN.
    """
    s = _COMPANY_SUFFIX.sub(' ', raw.strip().upper())
    s = re.sub(r'[^A-Z0-9\s]', '', s)
    return re.sub(r'\s+', ' ', s).strip()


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
