"""Invoice dataclass produced by the PR extractor + adapter to engine's InvoiceRecord.

Per PR_Parsing_Production_Logic.md Stage 6: the extractor emits a lightweight
`Invoice` dataclass shaped exactly as the doc specifies. The matching engine
consumes the existing pydantic `InvoiceRecord`, so `to_invoice_record()`
converts between the two without changing the engine's contract.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as _date_cls
from decimal import Decimal
from typing import Optional

from gst_ia_core.models.invoice import InvoiceRecord, SupplyType


@dataclass
class Invoice:
    """Lightweight PR record per the production-logic doc.

    `supply_type` is a string ('B2B' by default) — the adapter maps it to
    the engine's SupplyType enum.
    """
    source: str
    vendor_gstin: str
    vendor_name: str
    invoice_number: str
    invoice_date: _date_cls
    supply_type: str
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    cess: Decimal
    total_tax: Decimal
    total_value: Decimal
    itc_available: bool = True
    itc_eligible_amount: Decimal = field(default_factory=lambda: Decimal('0'))
    is_reverse_charge: bool = False
    itc_blocked_reason: Optional[str] = None
    filing_date: Optional[_date_cls] = None


def to_invoice_record(
    inv: Invoice,
    tenant_id: str,
    job_id: str,
    row_counter: int,
) -> InvoiceRecord:
    """Convert an extractor Invoice to the engine's InvoiceRecord.

    raw_source_key follows the legacy format: 'raw:{tenant}:{job}:PR:{n}'.
    gst_rate is recomputed from taxable_value + total_tax (engine uses it
    only for display / vendor scoring).
    """
    if inv.taxable_value > Decimal('0') and inv.total_tax > Decimal('0'):
        gst_rate = (inv.total_tax / inv.taxable_value * Decimal('100')).quantize(Decimal('0.01'))
    else:
        gst_rate = Decimal('0')

    try:
        supply_enum = SupplyType(inv.supply_type)
    except ValueError:
        supply_enum = SupplyType.B2B

    raw_key = f'raw:{tenant_id}:{job_id}:PR:{row_counter}'
    return InvoiceRecord(
        source='purchase_register',
        vendor_gstin=inv.vendor_gstin,
        invoice_number=inv.invoice_number,
        invoice_date=inv.invoice_date,
        supply_type=supply_enum,
        taxable_value=inv.taxable_value,
        igst=inv.igst,
        cgst=inv.cgst,
        sgst=inv.sgst,
        cess=inv.cess,
        total_tax=inv.total_tax,
        total_value=inv.total_value,
        gst_rate=gst_rate,
        itc_available=inv.itc_available,
        itc_eligible_amount=inv.itc_eligible_amount,
        is_reverse_charge=inv.is_reverse_charge,
        itc_blocked_reason=inv.itc_blocked_reason,
        filing_date=inv.filing_date,
        vendor_name=inv.vendor_name or None,
        raw_source_key=raw_key,
    )
