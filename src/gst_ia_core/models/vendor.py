from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Optional

from pydantic import BaseModel


class RiskTier(StrEnum):
    HIGH = 'HIGH'
    MEDIUM = 'MEDIUM'
    LOW = 'LOW'


class VendorRiskScore(BaseModel):
    vendor_gstin: str
    vendor_name: Optional[str] = None
    risk_tier: RiskTier
    match_rate_pct: Decimal
    months_analysed: int
    total_itc_at_risk_inr: Decimal
    last_updated: datetime


class VendorSummary(BaseModel):
    """Per-vendor aggregate inside ReconcileResult."""
    vendor_gstin: str
    vendor_name: Optional[str] = None
    match_rate_pct: Decimal
    itc_at_risk_inr: Decimal
    invoice_count: int
    risk_tier: RiskTier
