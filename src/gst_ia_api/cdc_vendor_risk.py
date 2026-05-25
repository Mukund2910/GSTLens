"""Python mirror of the vendor_risk_cdc SQL trigger logic.

The actual trigger lives in infra/pgvector/setup.sql.  This module
provides the same deterministic CASE WHEN logic in pure Python so it can
be unit-tested without a running PostgreSQL instance, and so the API layer
can pre-compute tier changes before writing to the DB.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from gst_ia_api.metrics import cdc_triggers_total


# ── Risk tier constants ───────────────────────────────────────────────────────

TIER_HIGH   = 'HIGH'
TIER_MEDIUM = 'MEDIUM'
TIER_LOW    = 'LOW'

VALID_TIERS = frozenset({TIER_HIGH, TIER_MEDIUM, TIER_LOW})

# Thresholds (mirror the SQL CASE WHEN exactly)
_MATCH_RATE_HIGH_THRESHOLD   = Decimal('70')   # < 70 → HIGH
_MATCH_RATE_MEDIUM_THRESHOLD = Decimal('90')   # < 90 → MEDIUM


def compute_risk_tier(match_rate_pct: Decimal, late_filing_count: int) -> str:
    """Return the vendor risk tier using the same logic as the SQL CDC trigger.

    HIGH   — avg match_rate_pct < 70 OR late_filing_count >= 2
    MEDIUM — avg match_rate_pct < 90 OR late_filing_count == 1
    LOW    — everything else

    Args:
        match_rate_pct: Average match rate across the look-back window (0–100).
        late_filing_count: Number of periods in the window where filed_on_time=False.
    """
    if match_rate_pct < _MATCH_RATE_HIGH_THRESHOLD or late_filing_count >= 2:
        return TIER_HIGH
    if match_rate_pct < _MATCH_RATE_MEDIUM_THRESHOLD or late_filing_count == 1:
        return TIER_MEDIUM
    return TIER_LOW


def tier_changed(old_tier: Optional[str], new_tier: str) -> bool:
    """Return True if the tier is genuinely different from the prior stored value.

    A None old_tier (vendor not yet in vendor_risk_scores) never counts as a
    change for webhook purposes — the first write is just an initialisation.
    """
    if old_tier is None:
        return False
    return old_tier != new_tier


def should_fire_risk_change_webhook(old_tier: Optional[str], new_tier: str) -> bool:
    """Return True when a tier change warrants a vendor.risk_changed webhook.

    Only fires when the tier actually moves — same tier → same tier never alerts.
    Also increments the CDC trigger counter for every evaluation.
    """
    cdc_triggers_total.inc()
    return tier_changed(old_tier, new_tier)
