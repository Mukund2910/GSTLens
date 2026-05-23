from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from gst_ia_core.models.invoice import MatchResult, MatchStatus
from gst_ia_core.models.vendor import RiskTier, VendorSummary

_SAFE_STATUSES = frozenset({
    MatchStatus.MATCHED,
    MatchStatus.FUZZY_MATCH,
    MatchStatus.PROBABLE_MATCH,
})

_TWO = Decimal('0.01')


class VendorScorer:
    """Aggregate per-vendor match rates and assign risk tiers.

    Risk tiers:
      LOW    — match_rate_pct ≥ 90%
      MEDIUM — 70% ≤ match_rate_pct < 90%
      HIGH   — match_rate_pct < 70%
    """

    def score(self, match_results: list[MatchResult]) -> list[VendorSummary]:
        vendor_totals: dict[str, int] = {}
        vendor_matched: dict[str, int] = {}
        vendor_at_risk: dict[str, Decimal] = {}

        for result in match_results:
            gstin = self._gstin(result)
            if not gstin:
                continue
            vendor_totals[gstin] = vendor_totals.get(gstin, 0) + 1
            vendor_matched[gstin] = vendor_matched.get(gstin, 0) + (
                1 if result.match_status in _SAFE_STATUSES else 0
            )
            vendor_at_risk[gstin] = vendor_at_risk.get(gstin, Decimal('0')) + result.itc_at_risk

        summaries: list[VendorSummary] = []
        for gstin, total in vendor_totals.items():
            matched = vendor_matched.get(gstin, 0)
            rate = (Decimal(matched) / Decimal(total) * Decimal('100')).quantize(
                _TWO, rounding=ROUND_HALF_UP
            )
            summaries.append(VendorSummary(
                vendor_gstin=gstin,
                match_rate_pct=rate,
                itc_at_risk_inr=vendor_at_risk.get(gstin, Decimal('0')),
                invoice_count=total,
                risk_tier=self._tier(rate),
            ))

        return sorted(summaries, key=lambda s: s.match_rate_pct)

    @staticmethod
    def _gstin(result: MatchResult) -> str:
        if result.pr_ref:
            return result.pr_ref.vendor_gstin
        if result.gstr2b_ref:
            return result.gstr2b_ref.vendor_gstin
        return ''

    @staticmethod
    def _tier(rate: Decimal) -> RiskTier:
        if rate >= Decimal('90'):
            return RiskTier.LOW
        if rate >= Decimal('70'):
            return RiskTier.MEDIUM
        return RiskTier.HIGH
