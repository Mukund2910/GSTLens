from __future__ import annotations

from decimal import Decimal

from gst_ia_core.models.invoice import MatchResult, MatchStatus


class RCMCalculator:
    """Sum reverse-charge liability from REVERSE_CHARGE MatchResults.

    The liability is the total_value of the matched GSTR-2B record
    (preferred over PR, as 2B is the authoritative source for RCM).
    """

    def calculate(self, match_results: list[MatchResult]) -> Decimal:
        total = Decimal('0')
        for result in match_results:
            if result.match_status != MatchStatus.REVERSE_CHARGE:
                continue
            ref = result.gstr2b_ref or result.pr_ref
            if ref is not None:
                total += ref.total_value
        return total
