from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, Field

from gst_ia_core.models.enrichment import ITCBlockSummaryItem, VendorMessage
from gst_ia_core.models.invoice import MatchResult
from gst_ia_core.models.notice import NoticeRecord
from gst_ia_core.models.vendor import RiskTier, VendorRiskScore, VendorSummary


# ─── Sub-models used inside task results ─────────────────────────────────────

class CDNRNote(BaseModel):
    """A single credit or debit note from GSTR-2B, surfaced separately from B2B matches."""
    supplier_gstin: str
    supplier_name: str
    note_number: str
    note_date: date
    note_type: Literal['CREDIT', 'DEBIT']
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    itc_impact: Decimal  # negative = ITC reduced (credit note), positive = ITC added (debit note)


class AnomalyFlag(BaseModel):
    """A compliance anomaly detected during reconciliation."""
    anomaly_type: str   # LATE_FILER | BULK_FILING | DUPLICATE_INV | OUT_OF_PERIOD | GSTIN_CHECKSUM
    severity: Literal['HIGH', 'MEDIUM', 'LOW']
    supplier_gstin: Optional[str] = None
    supplier_name: Optional[str] = None
    invoice_number: Optional[str] = None
    description: str

class FilingDiscrepancy(BaseModel):
    field: str
    gstr1_value: Decimal
    gstr3b_value: Decimal
    difference: Decimal
    description: str


class PeriodSummary(BaseModel):
    """Compact per-period snapshot inside MultiPeriodTrendResult."""
    period: str  # e.g. '032024'
    itc_safe_inr: Decimal
    itc_at_risk_inr: Decimal
    match_rate_pct: Decimal
    invoice_count: int


class ISDEntry(BaseModel):
    isd_gstin: str
    invoice_number: str
    igst_credit: Decimal
    cgst_credit: Decimal
    sgst_credit: Decimal
    recipient_gstin: str
    distribution_amount: Decimal
    is_correctly_distributed: bool


class AuditIssue(BaseModel):
    issue_type: str  # 'invalid_gstin' | 'duplicate_invoice' | 'missing_field'
    invoice_number: Optional[str] = None
    vendor_gstin: Optional[str] = None
    field: Optional[str] = None
    description: str


# ─── 9 Task Result Models (discriminated union on task_type) ─────────────────

class ReconcileResult(BaseModel):
    task_type: Literal['GSTR2B_RECONCILE'] = 'GSTR2B_RECONCILE'
    match_results: list[MatchResult]
    matched_count: int
    fuzzy_match_count: int
    probable_match_count: int
    in_pr_not_2b_count: int
    in_2b_not_pr_count: int
    amount_mismatch_count: int
    date_mismatch_count: int
    gstin_invalid_count: int
    duplicate_in_pr_count: int
    total_pr_invoices: int
    total_2b_invoices: int
    itc_safe_inr: Decimal          # confirmed ITC net of CDNR adjustments
    itc_at_risk_inr: Decimal
    itc_pending_confirmation_inr: Decimal
    itc_blocked_inr: Decimal = Decimal('0')   # ITC_BLOCKED invoices (POS mismatch etc.)
    cdnr_net_inr: Decimal = Decimal('0')      # net CDNR impact (negative = credit notes)
    rcm_liability_inr: Decimal
    vendor_summary: list[VendorSummary]
    parsing_warnings: list[str]
    cdnr_notes: list[CDNRNote] = []           # all credit/debit notes from GSTR-2B
    anomaly_log: list[AnomalyFlag] = []       # compliance anomalies detected
    vendor_messages: list[VendorMessage] = []
    itc_block_summary: list[ITCBlockSummaryItem] = []


class VendorRiskResult(BaseModel):
    task_type: Literal['VENDOR_RISK_SCORE'] = 'VENDOR_RISK_SCORE'
    vendor_scores: list[VendorRiskScore]
    high_risk_count: int
    medium_risk_count: int
    low_risk_count: int
    periods_analysed: list[str]
    total_vendors_scored: int


class CashFlowImpactResult(BaseModel):
    task_type: Literal['CASH_FLOW_IMPACT'] = 'CASH_FLOW_IMPACT'
    itc_at_risk_inr: Decimal
    itc_safe_inr: Decimal
    itc_pending_confirmation_inr: Decimal
    top_risk_vendors: list[VendorSummary]
    match_results: list[MatchResult]
    total_invoices: int


class NoticeResponseResult(BaseModel):
    task_type: Literal['NOTICE_RESPONSE_DRAFT'] = 'NOTICE_RESPONSE_DRAFT'
    notice: NoticeRecord
    drafted_response: str
    required_sections: list[str]
    section_completeness_score: Decimal  # 0.0–1.0; <0.8 forces confidence=LOW
    similar_notices_used: int
    response_word_count: int


class FilingConsistencyResult(BaseModel):
    task_type: Literal['FILING_CONSISTENCY_CHECK'] = 'FILING_CONSISTENCY_CHECK'
    discrepancies: list[FilingDiscrepancy]
    discrepancy_count: int
    gstr1_total_taxable: Decimal
    gstr3b_total_taxable: Decimal
    difference_inr: Decimal
    is_consistent: bool


class PurchaseRegisterAuditResult(BaseModel):
    task_type: Literal['PURCHASE_REGISTER_AUDIT'] = 'PURCHASE_REGISTER_AUDIT'
    issues: list[AuditIssue]
    total_invoices: int
    issues_count: int
    invalid_gstin_count: int
    duplicate_invoice_count: int
    missing_field_count: int
    source_system_detected: str


class TrendDirection(StrEnum):
    IMPROVING = 'improving'
    STABLE = 'stable'
    DETERIORATING = 'deteriorating'


class MultiPeriodTrendResult(BaseModel):
    task_type: Literal['MULTI_PERIOD_TREND'] = 'MULTI_PERIOD_TREND'
    periods: list[str]
    period_summaries: list[PeriodSummary]
    trend_direction: TrendDirection
    avg_match_rate_pct: Decimal
    total_itc_at_risk_inr: Decimal
    vendor_causing_most_risk: Optional[str] = None


class RCMLiabilityResult(BaseModel):
    task_type: Literal['RCM_LIABILITY_CHECK'] = 'RCM_LIABILITY_CHECK'
    rcm_match_results: list[MatchResult]
    total_rcm_liability_inr: Decimal
    rcm_invoice_count: int
    self_invoiced_count: int


class ISDDistributionResult(BaseModel):
    task_type: Literal['ISD_DISTRIBUTION_CHECK'] = 'ISD_DISTRIBUTION_CHECK'
    isd_entries: list[ISDEntry]
    total_isd_credit: Decimal
    correctly_distributed_count: int
    incorrectly_distributed_count: int
    distribution_issues: list[str]


# ─── Discriminated union — task_result is NEVER a dict ───────────────────────

TaskResultUnion = Annotated[
    Union[
        ReconcileResult,
        VendorRiskResult,
        CashFlowImpactResult,
        NoticeResponseResult,
        FilingConsistencyResult,
        PurchaseRegisterAuditResult,
        MultiPeriodTrendResult,
        RCMLiabilityResult,
        ISDDistributionResult,
    ],
    Field(discriminator='task_type'),
]
