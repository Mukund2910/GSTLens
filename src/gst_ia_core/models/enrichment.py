from __future__ import annotations

from decimal import Decimal
from typing import Optional

from pydantic import BaseModel


# ── Vendor Communication Intelligence ─────────────────────────────────────────

class VendorMessage(BaseModel):
    email_subject: str
    email_body: str          # 3-5 sentences, formal register
    whatsapp_body: str       # 2-3 sentences, conversational; must be <300 chars
    tone_used: str           # 'polite' | 'firm' | 'urgent'
    language_used: str       # 'en' | 'hi'


# ── GSTR-2B Anomaly Explainer ─────────────────────────────────────────────────

ROOT_CAUSE_TAXONOMY = frozenset({
    'VENDOR_DID_NOT_FILE',
    'VENDOR_FILED_LATE',
    'WRONG_GSTIN_FILED',
    'WRONG_PERIOD_FILED',
    'AMOUNT_MISMATCH_FILED',
    'INVOICE_NOT_INCLUDED',
    'CLASSIFICATION_ERROR',
    'UNKNOWN',
})

AUTO_RESOLVABLE_CAUSES = frozenset({'VENDOR_FILED_LATE', 'WRONG_PERIOD_FILED'})


class MismatchExplanation(BaseModel):
    root_cause: str              # One of ROOT_CAUSE_TAXONOMY
    root_cause_confidence: str   # 'high' | 'medium' | 'low'
    plain_english_reason: str    # 1-2 sentences, CA audience; under 200 chars
    recommended_action: str      # Specific, not generic; under 300 chars
    urgency: str                 # 'immediate' | 'this_week' | 'next_reconciliation'
    can_auto_resolve: bool       # True if likely to appear in next period's 2B


# ── ITC Eligibility Advisor ───────────────────────────────────────────────────

ITC_DISCLAIMER = (
    'Consult a qualified CA before taking any action on blocked ITC. '
    'This is analysis only, not tax advice.'
)

REASON_CODE_LOOKUP: dict[str, str] = {
    'Rule 86A':            'ITC temporarily blocked by tax officer under Rule 86A',
    'Section 17(5)(a)':   'Motor vehicles and other conveyances — blocked',
    'Section 17(5)(b)':   'Food, beverages, outdoor catering — blocked',
    'Section 17(5)(c)':   'Club membership, health services — blocked',
    'Section 17(5)(d)':   'Travel benefits for employees — blocked',
    'Section 17(5)(g)':   'Works contract for immovable property — blocked',
    'Section 17(5)(h)':   'Goods/services for personal consumption — blocked',
    'IGST20':             'Provisional ITC — only 20% claimable pending reconciliation',
    'ITC50':              'Restricted ITC — only 50% claimable under transition rules',
    'Exempt':             'Supply is exempt from GST — no ITC available',
    'Composition':        'Vendor is under Composition Scheme — no ITC available',
    'Consumer':           'B2C supply — ITC not available to buyer',
}

PERMANENTLY_BLOCKED_CODES = frozenset({
    'Section 17(5)(a)',
    'Section 17(5)(b)',
    'Section 17(5)(c)',
    'Section 17(5)(d)',
    'Section 17(5)(g)',
    'Section 17(5)(h)',
    'Exempt',
    'Composition',
    'Consumer',
})

CONTESTABLE_CODES = frozenset({'Rule 86A', 'IGST20', 'ITC50'})

VALID_RECOVERY_CHANCES = frozenset({'high', 'medium', 'low', 'none'})


class ITCBlockExplanation(BaseModel):
    reason_plain_english: str
    is_permanent_block: bool
    is_contestable: bool
    resolution_path: str               # under 500 chars
    business_type_note: Optional[str] = None
    estimated_recovery_chance: str     # 'high' | 'medium' | 'low' | 'none'
    disclaimer: str = ITC_DISCLAIMER   # always overwritten by code — never LLM


class ITCBlockSummaryItem(BaseModel):
    vendor_name: str
    invoice_number: str
    amount_blocked: Decimal
    explanation: ITCBlockExplanation
