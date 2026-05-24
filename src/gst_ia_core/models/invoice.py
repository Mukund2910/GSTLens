from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Optional

from pydantic import BaseModel


class SupplyType(StrEnum):
    B2B = 'B2B'
    B2BA = 'B2BA'
    CDNR = 'CDNR'
    CDNA = 'CDNA'
    ISD = 'ISD'
    IMPG = 'IMPG'
    IMPGSEZ = 'IMPGSEZ'


class MatchStatus(StrEnum):
    MATCHED = 'MATCHED'
    FUZZY_MATCH = 'FUZZY_MATCH'
    PROBABLE_MATCH = 'PROBABLE_MATCH'
    AMOUNT_MISMATCH = 'AMOUNT_MISMATCH'
    DATE_MISMATCH = 'DATE_MISMATCH'
    IN_PR_NOT_2B = 'IN_PR_NOT_2B'
    IN_2B_NOT_PR = 'IN_2B_NOT_PR'
    GSTIN_INVALID = 'GSTIN_INVALID'
    DUPLICATE_IN_PR = 'DUPLICATE_IN_PR'
    REVERSE_CHARGE = 'REVERSE_CHARGE'
    ITC_BLOCKED = 'ITC_BLOCKED'
    PARTIAL_ITC = 'PARTIAL_ITC'
    DIFF_PERCENT = 'DIFF_PERCENT'


class InvoiceRecord(BaseModel):
    source: Literal['gstr2b', 'purchase_register']
    vendor_gstin: str
    invoice_number: str
    invoice_date: date
    supply_type: SupplyType
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    cess: Decimal = Decimal('0')
    total_tax: Decimal
    total_value: Decimal
    gst_rate: Decimal
    itc_available: bool
    itc_eligible_amount: Decimal
    is_reverse_charge: bool
    diff_percent: Optional[Decimal] = None
    itc_blocked_reason: Optional[str] = None
    raw_source_key: str  # Redis ref — TTL=3600, format: raw:{tenant_id}:{job_id}:{record_id}


class InvoiceRecordRef(BaseModel):
    """Lightweight reference stored in MatchResult — full row lives in Redis."""
    raw_source_key: str
    vendor_gstin: str
    invoice_number: str
    invoice_date: date
    total_value: Decimal


class MatchResult(BaseModel):
    match_status: MatchStatus
    pr_ref: Optional[InvoiceRecordRef] = None
    gstr2b_ref: Optional[InvoiceRecordRef] = None
    itc_at_risk: Decimal
    itc_confirmed: Decimal
    itc_pending_confirmation: Decimal  # Non-zero only for PROBABLE_MATCH
    mismatch_fields: list[str]
    mismatch_details: dict
    vendor_name: Optional[str] = None
    action_required: str
    requires_human_confirmation: bool  # Enforced True for PROBABLE_MATCH at model level
    explanation: Optional[Any] = None  # MismatchExplanation when enriched — avoids circular import
