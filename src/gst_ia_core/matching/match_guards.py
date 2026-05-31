"""Edge-case guards from PR_Parsing_Production_Logic.md:
  - classify_period_mismatch  → categorise IN_2B_NOT_PR by date offset to period
  - amount_collision_risk     → detect Pass 4b false-match risk
  - detect_decimal_shift      → catch 10× / 100× data-entry errors
  - check_invoice_number_collision → guard Pass 3 name-fallback matches
"""
from __future__ import annotations

from calendar import monthrange
from datetime import date
from decimal import Decimal
from typing import Callable, Iterable, Tuple


# ─────────────────────────────────────────────────────────────────────────────
# classify_period_mismatch
# ─────────────────────────────────────────────────────────────────────────────

def classify_period_mismatch(
    g_invoice,
    period_year: int,
    period_month: int,
) -> str:
    """Classify an IN_2B_NOT_PR record by how far its date is from the period.

    Returns one of:
      'PRIOR_MONTH_LATE_FILING' | 'STALE_INVOICE_CLAIMABLE' |
      'VERY_OLD_INVOICE' | 'FUTURE_DATED_INVOICE' |
      'CURRENT_PERIOD_NOT_BOOKED'
    """
    period_start = date(period_year, period_month, 1)
    period_end   = date(period_year, period_month,
                        monthrange(period_year, period_month)[1])

    inv_date = g_invoice.invoice_date
    if inv_date < period_start:
        months_old = (
            (period_year - inv_date.year) * 12
            + (period_month - inv_date.month)
        )
        if months_old == 1:
            return 'PRIOR_MONTH_LATE_FILING'
        if months_old <= 3:
            return 'STALE_INVOICE_CLAIMABLE'
        return 'VERY_OLD_INVOICE'

    if inv_date > period_end:
        return 'FUTURE_DATED_INVOICE'

    return 'CURRENT_PERIOD_NOT_BOOKED'


# ─────────────────────────────────────────────────────────────────────────────
# amount_collision_risk
# ─────────────────────────────────────────────────────────────────────────────

_TOLERANCE_ONE = Decimal('1')


def amount_collision_risk(
    pr_record,
    gstr2b_record,
    all_pr_records: Iterable,
    all_2b_records: Iterable,
) -> bool:
    """Return True when an amount-based match has high collision risk.

    High risk = ≥2 other GSTR-2B records OR ≥2 other PR records carry the same
    total_value ±₹1 (i.e. the amount is not distinctive enough to anchor a
    Pass 4b false match).
    """
    target_amount = pr_record.total_value

    similar_2b = 0
    for g in all_2b_records:
        if g is gstr2b_record:
            continue
        if g.vendor_gstin == gstr2b_record.vendor_gstin:
            continue
        if abs(g.total_value - target_amount) <= _TOLERANCE_ONE:
            similar_2b += 1
            if similar_2b >= 2:
                break

    similar_pr = 0
    pr_name_upper = (pr_record.vendor_name or '').upper()
    for p in all_pr_records:
        if p is pr_record:
            continue
        if (p.vendor_name or '').upper() == pr_name_upper:
            continue
        if abs(p.total_value - target_amount) <= _TOLERANCE_ONE:
            similar_pr += 1
            if similar_pr >= 2:
                break

    return similar_2b >= 2 or similar_pr >= 2


# ─────────────────────────────────────────────────────────────────────────────
# detect_decimal_shift
# ─────────────────────────────────────────────────────────────────────────────

_DECIMAL_FACTORS = (Decimal('10'), Decimal('100'), Decimal('0.1'), Decimal('0.01'))
_DECIMAL_SHIFT_TOLERANCE = Decimal('0.01')


def detect_decimal_shift(pr_record, matched_2b_record) -> Tuple[bool, Decimal]:
    """Detect a 10× / 100× / 0.1× / 0.01× data-entry error.

    Returns (is_decimal_shift, correct_amount). When True, the engine should
    override the match status to AMOUNT_MISMATCH with a "Possible 10× data
    entry error" note. correct_amount is the GSTR-2B total when shifted, else
    the PR total.
    """
    pr_total = pr_record.total_value
    g_total  = matched_2b_record.total_value
    if g_total == Decimal('0'):
        return False, pr_total
    ratio = pr_total / g_total
    for factor in _DECIMAL_FACTORS:
        if abs(ratio - factor) < _DECIMAL_SHIFT_TOLERANCE:
            return True, g_total
    return False, pr_total


# ─────────────────────────────────────────────────────────────────────────────
# check_invoice_number_collision
# ─────────────────────────────────────────────────────────────────────────────

def check_invoice_number_collision(
    pr_invoice_number: str,
    pr_vendor_name: str,
    all_2b_records: Iterable,
    normalise_fn: Callable[[str], str],
) -> int:
    """Return the count of distinct GSTINs in GSTR-2B carrying the same
    normalised invoice number as the PR row.

    A return > 1 means the invoice number is not distinctive enough to anchor
    a Pass 3 (no-GSTIN, name-fallback) match without a very strong name score.
    """
    norm_target = normalise_fn(pr_invoice_number)
    if not norm_target:
        return 0
    matching_gstins = set()
    for g in all_2b_records:
        if normalise_fn(g.invoice_number) == norm_target:
            matching_gstins.add(g.vendor_gstin)
    return len(matching_gstins)
