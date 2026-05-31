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
        vendor_names: dict[str, str] = {}

        for result in match_results:
            gstin = self._gstin(result)
            if not gstin:
                continue
            vendor_totals[gstin] = vendor_totals.get(gstin, 0) + 1
            vendor_matched[gstin] = vendor_matched.get(gstin, 0) + (
                1 if result.match_status in _SAFE_STATUSES else 0
            )
            vendor_at_risk[gstin] = vendor_at_risk.get(gstin, Decimal('0')) + result.itc_at_risk
            # Track the best-available vendor name (prefer 2B trade name)
            if gstin not in vendor_names:
                name = self._vendor_name(result)
                if name:
                    vendor_names[gstin] = name

        summaries: list[VendorSummary] = []
        for gstin, total in vendor_totals.items():
            matched = vendor_matched.get(gstin, 0)
            rate = (Decimal(matched) / Decimal(total) * Decimal('100')).quantize(
                _TWO, rounding=ROUND_HALF_UP
            )
            summaries.append(VendorSummary(
                vendor_gstin=gstin,
                vendor_name=vendor_names.get(gstin),
                match_rate_pct=rate,
                itc_at_risk_inr=vendor_at_risk.get(gstin, Decimal('0')),
                invoice_count=total,
                risk_tier=self._tier(rate),
            ))

        return sorted(summaries, key=lambda s: s.match_rate_pct)

    @staticmethod
    def _gstin(result: MatchResult) -> str:
        # Always prefer GSTR-2B GSTIN — it is authoritative (direct from GSTN portal).
        # PR GSTIN is '' for Tally exports or may be a misparse of an amount column.
        if result.gstr2b_ref and result.gstr2b_ref.vendor_gstin:
            return result.gstr2b_ref.vendor_gstin
        if result.pr_ref and result.pr_ref.vendor_gstin:
            gstin = result.pr_ref.vendor_gstin.strip()
            if len(gstin) == 15 and gstin[:2].isdigit():
                return gstin
        return ''

    @staticmethod
    def _vendor_name(result: MatchResult) -> str:
        # Prefer GSTR-2B trade name (from GSTN portal); fall back to PR name
        if result.gstr2b_ref and result.gstr2b_ref.vendor_name:
            return result.gstr2b_ref.vendor_name
        if result.pr_ref and result.pr_ref.vendor_name:
            return result.pr_ref.vendor_name
        return ''

    @staticmethod
    def _tier(rate: Decimal) -> RiskTier:
        if rate >= Decimal('90'):
            return RiskTier.LOW
        if rate >= Decimal('70'):
            return RiskTier.MEDIUM
        return RiskTier.HIGH
