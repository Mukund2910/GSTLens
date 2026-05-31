"""PR record-level validation — Stage 5 of PR_Parsing_Production_Logic.md.

Runs after extraction to flag dataset-level anomalies and drop true duplicates.

All checks produce per-record anomaly dicts with: type, severity, detail,
source, vendor, gstin, invoice_number, invoice_date. Records are included
EXCEPT a second-or-later occurrence of a DUPLICATE_IN_PR pair.
"""
from __future__ import annotations

import re
from calendar import monthrange
from datetime import date
from decimal import Decimal
from typing import Dict, List, Tuple

from gst_ia_core.parsers.pr_invoice import Invoice


_GSTIN_RE = re.compile(r'^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]$')
_NON_ALNUM = re.compile(r'[^A-Z0-9]')


def _attach_meta(anomalies: List[dict], r: Invoice) -> None:
    for a in anomalies:
        a.update({
            'source':         'purchase_register',
            'vendor':         r.vendor_name,
            'gstin':          r.vendor_gstin,
            'invoice_number': r.invoice_number,
            'invoice_date':   str(r.invoice_date),
        })


def validate_pr_records(
    records: List[Invoice],
    period_year: int,
    period_month: int,
    company_gstin: str = '',
) -> Tuple[List[Invoice], List[dict]]:
    """Stage 5: return (clean_records, anomalies).

    - Date range: earliest_ok = Jan 1 of (period_year - 2);
                  latest_ok   = last day of period_year/period_month.
    - All checks produce warnings; records are included unless they are a
      second occurrence of a duplicate.
    """
    earliest_ok = date(period_year - 2, 1, 1)
    latest_ok   = date(period_year, period_month,
                       monthrange(period_year, period_month)[1])

    clean: List[Invoice] = []
    anomalies: List[dict] = []
    seen: Dict[Tuple[str, str], int] = {}

    for i, r in enumerate(records):
        row_anomalies: List[dict] = []

        # ── Date range ───────────────────────────────────────────────────────
        if r.invoice_date < earliest_ok:
            row_anomalies.append({
                'type':     'DATE_TOO_OLD',
                'severity': 'MEDIUM',
                'detail':   f'Invoice date {r.invoice_date} is over 2 years old',
            })
        if r.invoice_date > latest_ok:
            row_anomalies.append({
                'type':     'FUTURE_DATE',
                'severity': 'HIGH',
                'detail':   f'Invoice date {r.invoice_date} is after period end {latest_ok}',
            })

        # ── Amount sanity ────────────────────────────────────────────────────
        recomputed_total = r.taxable_value + r.total_tax
        if abs(recomputed_total - r.total_value) > Decimal('1'):
            row_anomalies.append({
                'type':     'AMOUNT_INCONSISTENCY',
                'severity': 'LOW',
                'detail':   (
                    f'taxable({r.taxable_value}) + total_tax({r.total_tax}) = '
                    f'{recomputed_total} but total_value = {r.total_value}'
                ),
            })

        # ── GSTIN format safety net ──────────────────────────────────────────
        if r.vendor_gstin and not _GSTIN_RE.match(r.vendor_gstin):
            row_anomalies.append({
                'type':     'INVALID_GSTIN_FORMAT',
                'severity': 'HIGH',
                'detail':   f'vendor_gstin "{r.vendor_gstin}" does not match GSTIN pattern',
            })

        # ── Inter/intra-state cross-check (only if both GSTINs present) ──────
        if r.vendor_gstin and company_gstin:
            vendor_state  = r.vendor_gstin[:2]
            company_state = company_gstin[:2]
            is_interstate = vendor_state != company_state
            if is_interstate and r.igst == Decimal('0') and r.total_tax > Decimal('0'):
                row_anomalies.append({
                    'type':     'INTERSTATE_BUT_NO_IGST',
                    'severity': 'HIGH',
                    'detail':   (
                        f'Vendor state {vendor_state} differs from company state '
                        f'{company_state} but IGST=0. Tax component may be wrong.'
                    ),
                })
            if (not is_interstate
                    and r.igst > Decimal('0')
                    and r.total_tax > Decimal('0')):
                row_anomalies.append({
                    'type':     'INTRASTATE_BUT_HAS_IGST',
                    'severity': 'MEDIUM',
                    'detail':   (
                        f'Same-state transaction but IGST={r.igst}. '
                        f'Should be CGST+SGST.'
                    ),
                })

        # ── Duplicate detection ──────────────────────────────────────────────
        norm_inv = _NON_ALNUM.sub('', r.invoice_number.upper())
        dedup_key = (
            (r.vendor_gstin or (r.vendor_name or '').upper()),
            norm_inv,
        )
        if dedup_key in seen:
            row_anomalies.append({
                'type':     'DUPLICATE_IN_PR',
                'severity': 'HIGH',
                'detail':   (
                    f'Invoice {r.invoice_number!r} from vendor '
                    f'{r.vendor_name!r} appears more than once in PR. '
                    f'First occurrence at record {seen[dedup_key]}.'
                ),
            })
        else:
            seen[dedup_key] = i

        # ── Zero-amount ─────────────────────────────────────────────────────
        if r.total_tax == Decimal('0') and r.taxable_value == Decimal('0'):
            row_anomalies.append({
                'type':     'ZERO_AMOUNT',
                'severity': 'LOW',
                'detail':   'Both taxable_value and total_tax are zero',
            })

        if row_anomalies:
            _attach_meta(row_anomalies, r)
            anomalies.extend(row_anomalies)

        # Include record except for duplicate second-or-later occurrences
        is_dup = any(a['type'] == 'DUPLICATE_IN_PR' for a in row_anomalies)
        if not is_dup:
            clean.append(r)

    return clean, anomalies
