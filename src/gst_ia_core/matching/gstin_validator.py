from __future__ import annotations

import re
from typing import Optional

# All 37 valid state codes as of 2024 (Ladakh added 2020, code 28 retired after AP bifurcation)
VALID_STATE_CODES: dict[str, str] = {
    '01': 'J&K',   '02': 'HP',  '03': 'PB',  '04': 'CH',  '05': 'UT',
    '06': 'HR',    '07': 'DL',  '08': 'RJ',  '09': 'UP',  '10': 'BR',
    '11': 'SK',    '12': 'AR',  '13': 'NL',  '14': 'MN',  '15': 'MI',
    '16': 'TR',    '17': 'ML',  '18': 'AS',  '19': 'WB',  '20': 'JH',
    '21': 'OR',    '22': 'CG',  '23': 'MP',  '24': 'GJ',  '25': 'DD',
    '26': 'DN',    '27': 'MH',  '29': 'KA',  '30': 'GA',  '31': 'LD',
    '32': 'KL',    '33': 'TN',  '34': 'PY',  '35': 'AN',  '36': 'TS',
    '37': 'AP',    '38': 'LA',
}

# GSTIN format: 2-digit state | 5-letter PAN prefix | 4-digit PAN numbers | 1-letter PAN suffix
#               | 1 entity code (1-9 or A-Z) | Z | 1 check char (0-9 or A-Z)
_GSTIN_REGEX = re.compile(
    r'^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$'
)

# Character set for Mod-36 checksum (0-9 then A-Z)
_CHARSET = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'


def _compute_check_digit(gstin_14: str) -> str:
    """Compute the 15th (check) character for a 14-character GSTIN prefix.

    Uses the Mod-36 algorithm: iterate right-to-left with alternating weights
    2 and 1, reduce each product (q//36 + q%36), sum, then (36 - sum%36) % 36.
    """
    factor = 2
    total = 0
    for char in reversed(gstin_14):
        val = _CHARSET.index(char) * factor
        total += val // 36 + val % 36
        factor = 3 - factor  # alternates: 2 → 1 → 2 → …
    return _CHARSET[(36 - total % 36) % 36]


def validate_gstin(gstin: str) -> tuple[bool, Optional[str]]:
    """Validate a GSTIN string. Returns (is_valid, error_reason).

    error_reason is None when is_valid is True.
    """
    if not isinstance(gstin, str):
        return False, 'not_a_string'

    gstin = gstin.strip().upper()

    if len(gstin) != 15:
        return False, f'wrong_length:{len(gstin)}'

    if not _GSTIN_REGEX.match(gstin):
        return False, 'invalid_format'

    state_code = gstin[:2]
    if state_code not in VALID_STATE_CODES:
        return False, f'invalid_state_code:{state_code}'

    expected_check = _compute_check_digit(gstin[:14])
    if gstin[14] != expected_check:
        return False, f'invalid_checksum:expected_{expected_check}_got_{gstin[14]}'

    return True, None


def normalise_gstin(gstin: str) -> str:
    """Strip whitespace and uppercase — minimal normalisation before validation."""
    return gstin.strip().upper()


def compute_check_digit(gstin_14: str) -> str:
    """Public wrapper — returns the valid 15th character for a 14-char prefix."""
    return _compute_check_digit(gstin_14.strip().upper())
