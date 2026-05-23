from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Optional

from pydantic import BaseModel


class NoticeType(StrEnum):
    ASMT_10 = 'ASMT_10'
    DRC_01 = 'DRC_01'
    DRC_03 = 'DRC_03'
    DRC_07 = 'DRC_07'
    REG_03 = 'REG_03'
    ADJ_01 = 'ADJ_01'


# Required response sections per notice type (used by structural validator)
NOTICE_REQUIRED_SECTIONS: dict[NoticeType, list[str]] = {
    NoticeType.ASMT_10: [
        'reference_acknowledgement',
        'discrepancy_explanation',
        'reconciliation_reference',
    ],
    NoticeType.DRC_01: [
        'reference_acknowledgement',
        'grounds_of_dispute_or_acceptance',
        'payment_details',
    ],
    NoticeType.DRC_03: [
        'voluntary_payment_acknowledgement',
        'period_covered',
        'amount_reference',
    ],
    NoticeType.DRC_07: [
        'order_reference',
        'appeal_intent',
        'payment_timeline',
    ],
    NoticeType.REG_03: [
        'query_reference',
        'response_per_query_point',
        'supporting_documents',
    ],
    NoticeType.ADJ_01: [
        'order_reference',
        'appeal_rights',
        'grounds_of_appeal',
    ],
}


class NoticeDiscrepancy(BaseModel):
    description: str
    period: Optional[str] = None
    amount: Optional[Decimal] = None
    field: Optional[str] = None


class NoticeRecord(BaseModel):
    notice_type: NoticeType
    reference_number: str
    notice_date: date
    taxpayer_gstin: str
    response_deadline: date
    discrepancies: list[NoticeDiscrepancy]
    demand_amount_inr: Optional[Decimal] = None
    was_ocr_processed: bool
    ocr_confidence: Optional[float] = None
