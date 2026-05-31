from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from typing import Optional

from gst_ia_core.models.invoice import InvoiceRecord, SupplyType
from gst_ia_core.models.task_results import AnomalyFlag

# ── Constants ─────────────────────────────────────────────────────────────────

# GSTN GSTR-1 filing deadline: 11th of the month AFTER the period
_LATE_FILER_DAY = 11

# More than N invoices from the same vendor filed on the same date = bulk filing flag
_BULK_FILING_THRESHOLD = 4

# Invoice date more than N days before the start of the GSTR-2B period = out-of-period
_OUT_OF_PERIOD_DAYS = 45

# Supply types that carry a filing_date (B2B, ECO, ISD, DNR)
_TYPES_WITH_FILING_DATE = frozenset({
    SupplyType.B2B, SupplyType.B2BA,
    SupplyType.ECO,
    SupplyType.ISD,
    SupplyType.DNR,
})


def _parse_period(period_str: str) -> Optional[tuple[int, int]]:
    """Return (month, year) from period strings like '042026', '04-2026', '2026-04'."""
    s = period_str.strip().replace('-', '').replace('/', '')
    if len(s) == 6:
        # MMYYYY (e.g. 042026) or YYYYMM (e.g. 202604)
        if int(s[:2]) <= 12:
            return int(s[:2]), int(s[2:])
        return int(s[4:]), int(s[:4])
    return None


class AnomalyDetector:
    """Detect compliance anomalies in a set of GSTR-2B records."""

    def detect(
        self,
        gstr2b_records: list[InvoiceRecord],
        period_str: str,
        pr_records: Optional[list[InvoiceRecord]] = None,
    ) -> list[AnomalyFlag]:
        period = _parse_period(period_str) if period_str else None
        flags: list[AnomalyFlag] = []

        flags.extend(self._check_late_filers(gstr2b_records, period))
        flags.extend(self._check_bulk_filing(gstr2b_records, period))
        flags.extend(self._check_duplicate_invoice_numbers(gstr2b_records))
        if period:
            flags.extend(self._check_out_of_period(gstr2b_records, period))
        if pr_records:
            flags.extend(self._check_duplicate_voucher_pr(pr_records))

        return flags

    # ── Late filers ───────────────────────────────────────────────────────────

    def _check_late_filers(
        self,
        records: list[InvoiceRecord],
        period: Optional[tuple[int, int]],
    ) -> list[AnomalyFlag]:
        """Flag suppliers whose GSTR-1 filing_date is after the 11th of the next month."""
        if period is None:
            return []

        period_month, period_year = period
        # Next month after period
        if period_month == 12:
            deadline = date(period_year + 1, 1, _LATE_FILER_DAY)
        else:
            deadline = date(period_year, period_month + 1, _LATE_FILER_DAY)

        late_vendors: dict[str, list[InvoiceRecord]] = defaultdict(list)
        for r in records:
            if r.supply_type not in _TYPES_WITH_FILING_DATE:
                continue
            if r.filing_date and r.filing_date > deadline:
                late_vendors[r.vendor_gstin].append(r)

        flags: list[AnomalyFlag] = []
        for gstin, recs in late_vendors.items():
            name = recs[0].vendor_name or gstin
            inv_count = len(recs)
            latest = max(r.filing_date for r in recs if r.filing_date)  # type: ignore[arg-type]
            flags.append(AnomalyFlag(
                anomaly_type='LATE_FILER',
                severity='HIGH',
                supplier_gstin=gstin,
                supplier_name=name,
                description=(
                    f'{name} filed {inv_count} invoice(s) late — '
                    f'GSTR-1 deadline was {deadline}, last filing date was {latest}. '
                    f'ITC availability may be deferred to next period.'
                ),
            ))
        return flags

    # ── Bulk filing ───────────────────────────────────────────────────────────

    def _check_bulk_filing(
        self,
        records: list[InvoiceRecord],
        period: Optional[tuple[int, int]],
    ) -> list[AnomalyFlag]:
        """Flag vendors who filed many invoices on a single date in a suspicious batch."""
        if period is None:
            return []

        period_month, period_year = period
        period_start = date(period_year, period_month, 1)

        # (gstin, filing_date) → [records]
        batches: dict[tuple[str, date], list[InvoiceRecord]] = defaultdict(list)
        for r in records:
            if r.supply_type not in _TYPES_WITH_FILING_DATE:
                continue
            if not r.filing_date:
                continue
            # Only flag batches filed well after period start (possible backdating)
            if (r.filing_date - period_start).days < 15:
                continue
            batches[(r.vendor_gstin, r.filing_date)].append(r)

        flags: list[AnomalyFlag] = []
        for (gstin, filing_dt), recs in batches.items():
            if len(recs) < _BULK_FILING_THRESHOLD:
                continue
            name = recs[0].vendor_name or gstin
            flags.append(AnomalyFlag(
                anomaly_type='BULK_FILING',
                severity='MEDIUM',
                supplier_gstin=gstin,
                supplier_name=name,
                description=(
                    f'{name} filed {len(recs)} invoices in a single batch on {filing_dt} '
                    f'— {(filing_dt - period_start).days} days after period start. '
                    f'Verify these invoices belong to this period.'
                ),
            ))
        return flags

    # ── Duplicate invoice numbers ─────────────────────────────────────────────

    def _check_duplicate_invoice_numbers(
        self,
        records: list[InvoiceRecord],
    ) -> list[AnomalyFlag]:
        """Flag invoice numbers that appear more than once from THE SAME supplier."""
        seen: dict[tuple[str, str], list[InvoiceRecord]] = defaultdict(list)
        for r in records:
            key = (r.vendor_gstin.strip().upper(), r.invoice_number.strip().upper())
            seen[key].append(r)

        flags: list[AnomalyFlag] = []
        for (gstin, inv_num), recs in seen.items():
            if len(recs) < 2:
                continue
            name = recs[0].vendor_name or gstin
            flags.append(AnomalyFlag(
                anomaly_type='DUPLICATE_INV',
                severity='HIGH',
                supplier_gstin=gstin,
                supplier_name=name,
                invoice_number=inv_num,
                description=(
                    f'{name}: invoice {inv_num!r} appears {len(recs)} times in GSTR-2B '
                    f'— possible duplicate reporting or credit/original mix-up.'
                ),
            ))
        return flags

    # ── Out-of-period invoices ────────────────────────────────────────────────

    def _check_out_of_period(
        self,
        records: list[InvoiceRecord],
        period: tuple[int, int],
    ) -> list[AnomalyFlag]:
        """Flag invoices whose date is more than 1 calendar month before the GSTR-2B period."""
        period_month, period_year = period
        period_start = date(period_year, period_month, 1)

        flags: list[AnomalyFlag] = []
        flagged_keys: set[tuple[str, str]] = set()

        for r in records:
            if r.supply_type not in {SupplyType.B2B, SupplyType.B2BA, SupplyType.ECO}:
                continue
            # Calendar months the invoice precedes the period
            months_old = (
                (period_start.year * 12 + period_start.month)
                - (r.invoice_date.year * 12 + r.invoice_date.month)
            )
            if months_old <= 1:
                continue
            key = (r.vendor_gstin, r.invoice_number)
            if key in flagged_keys:
                continue
            flagged_keys.add(key)
            name = r.vendor_name or r.vendor_gstin
            severity = 'HIGH' if months_old > 3 else 'MEDIUM'
            flags.append(AnomalyFlag(
                anomaly_type='OUT_OF_PERIOD',
                severity=severity,
                supplier_gstin=r.vendor_gstin,
                supplier_name=name,
                invoice_number=r.invoice_number,
                description=(
                    f'{name}: invoice {r.invoice_number!r} dated {r.invoice_date} '
                    f'is {months_old} month(s) before the GSTR-2B period — '
                    f'possibly a backdated or old invoice being claimed late.'
                ),
            ))
        return flags

    # ── Duplicate voucher numbers in PR ──────────────────────────────────────

    def _check_duplicate_voucher_pr(
        self,
        pr_records: list[InvoiceRecord],
    ) -> list[AnomalyFlag]:
        """Flag invoice/voucher numbers that appear more than once in the purchase register."""
        seen: dict[tuple[str, str], list[InvoiceRecord]] = defaultdict(list)
        for r in pr_records:
            key = (r.vendor_gstin.strip().upper(), r.invoice_number.strip().upper())
            seen[key].append(r)

        flags: list[AnomalyFlag] = []
        for (gstin, inv_num), recs in seen.items():
            if len(recs) < 2:
                continue
            name = recs[0].vendor_name or gstin or 'UNKNOWN'
            flags.append(AnomalyFlag(
                anomaly_type='DUPLICATE_VCH_PR',
                severity='HIGH',
                supplier_gstin=gstin,
                supplier_name=name,
                invoice_number=inv_num,
                description=(
                    f'{name}: voucher/invoice {inv_num!r} appears {len(recs)} times in the '
                    f'purchase register — possible duplicate entry or data import error.'
                ),
            ))
        return flags
