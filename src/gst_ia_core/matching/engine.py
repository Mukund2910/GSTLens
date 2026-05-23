from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Generator, Optional

from gst_ia_core.matching.fuzzy_matcher import (
    FUZZY_MATCH_THRESHOLD,
    PROBABLE_MATCH_THRESHOLD,
    fuzzy_invoice_similarity,
)
from gst_ia_core.matching.gstin_validator import validate_gstin
from gst_ia_core.matching.normaliser import normalise_invoice_number
from gst_ia_core.matching.rcm_calculator import RCMCalculator
from gst_ia_core.matching.vendor_scorer import VendorScorer
from gst_ia_core.models.invoice import (
    InvoiceRecord,
    InvoiceRecordRef,
    MatchResult,
    MatchStatus,
)
from gst_ia_core.models.task_results import ReconcileResult

# ── Constants ─────────────────────────────────────────────────────────────────

_AMOUNT_TOLERANCE = Decimal('1')  # ₹1 tolerance for Pass 3 amount check
_DATE_WINDOW_DAYS = 45            # max calendar-day gap for Pass 3


# ── Helpers ───────────────────────────────────────────────────────────────────

def _ref(record: InvoiceRecord) -> InvoiceRecordRef:
    return InvoiceRecordRef(
        raw_source_key=record.raw_source_key,
        vendor_gstin=record.vendor_gstin,
        invoice_number=record.invoice_number,
        invoice_date=record.invoice_date,
        total_value=record.total_value,
    )


def _days_apart(d1: date, d2: date) -> int:
    return abs((d1 - d2).days)


def _norm(gstin: str) -> str:
    return gstin.strip().upper()


# ── Engine ────────────────────────────────────────────────────────────────────

class ReconcileEngine:
    """Three-pass GST reconciliation engine.

    Pass 1 — Exact: GSTIN_norm + InvNo_norm + Date all exact → MATCHED
    Pass 2 — Fuzzy: GSTIN exact + Date exact + InvNo similarity ≥90% → FUZZY_MATCH
    Pass 3 — Amount recon: GSTIN exact + |amount| ≤ ₹1 + InvNo ≥85% + date ≤45d
              → PROBABLE_MATCH (itc_pending_confirmation only)

    All arithmetic is Decimal — zero float usage.
    """

    def reconcile(
        self,
        pr_records: list[InvoiceRecord],
        gstr2b_records: list[InvoiceRecord],
    ) -> ReconcileResult:
        results = list(self._match_generator(pr_records, gstr2b_records))
        return self._build_result(results, pr_records, gstr2b_records)

    # ── Main generator ────────────────────────────────────────────────────────

    def _match_generator(
        self,
        pr_records: list[InvoiceRecord],
        gstr2b_records: list[InvoiceRecord],
    ) -> Generator[MatchResult, None, None]:

        # ── Pre-flight: detect duplicates in PR ───────────────────────────────
        pr_seen: dict[tuple[str, str], int] = {}  # (gstin, norm_inv) → first idx
        pr_duplicates: set[int] = set()
        for i, pr in enumerate(pr_records):
            key = (_norm(pr.vendor_gstin), normalise_invoice_number(pr.invoice_number))
            if key in pr_seen:
                pr_duplicates.add(i)
                pr_duplicates.add(pr_seen[key])
            else:
                pr_seen[key] = i

        for i in pr_duplicates:
            pr = pr_records[i]
            yield MatchResult(
                match_status=MatchStatus.DUPLICATE_IN_PR,
                pr_ref=_ref(pr),
                gstr2b_ref=None,
                itc_at_risk=pr.itc_eligible_amount,
                itc_confirmed=Decimal('0'),
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=['invoice_number'],
                mismatch_details={'reason': 'duplicate invoice number in purchase register'},
                action_required='Remove duplicate invoice from purchase register',
                requires_human_confirmation=True,
            )

        # ── Pre-flight: GSTIN validation ──────────────────────────────────────
        pr_invalid: set[int] = set()
        for i, pr in enumerate(pr_records):
            if i in pr_duplicates:
                continue
            is_valid, reason = validate_gstin(pr.vendor_gstin)
            if not is_valid:
                pr_invalid.add(i)
                yield MatchResult(
                    match_status=MatchStatus.GSTIN_INVALID,
                    pr_ref=_ref(pr),
                    gstr2b_ref=None,
                    itc_at_risk=pr.itc_eligible_amount,
                    itc_confirmed=Decimal('0'),
                    itc_pending_confirmation=Decimal('0'),
                    mismatch_fields=['vendor_gstin'],
                    mismatch_details={'invalid_gstin': pr.vendor_gstin, 'reason': reason or ''},
                    action_required='Correct vendor GSTIN in purchase register',
                    requires_human_confirmation=False,
                )

        # ── Build 2B index for Pass 1 (exact) ────────────────────────────────
        # Maps (gstin, norm_inv_no, date) → (list_index, InvoiceRecord)
        gstr2b_exact: dict[tuple[str, str, date], tuple[int, InvoiceRecord]] = {}
        for j, g in enumerate(gstr2b_records):
            key: tuple[str, str, date] = (
                _norm(g.vendor_gstin),
                normalise_invoice_number(g.invoice_number),
                g.invoice_date,
            )
            gstr2b_exact[key] = (j, g)

        pr_done: set[int] = set(pr_duplicates) | set(pr_invalid)
        gstr2b_done: set[int] = set()

        # ── Pass 1: Exact ─────────────────────────────────────────────────────
        for i, pr in enumerate(pr_records):
            if i in pr_done:
                continue
            key = (
                _norm(pr.vendor_gstin),
                normalise_invoice_number(pr.invoice_number),
                pr.invoice_date,
            )
            if key in gstr2b_exact:
                j, gstr2b = gstr2b_exact[key]
                pr_done.add(i)
                gstr2b_done.add(j)
                yield self._classify_pair(pr, gstr2b, MatchStatus.MATCHED)

        # ── DATE_MISMATCH pre-pass: exact InvNo, wrong date ──────────────────
        # Must run before Pass 2/3 so a 100%-similar-but-wrong-date invoice
        # is not mis-classified as PROBABLE_MATCH.
        live_2b = [(j, g) for j, g in enumerate(gstr2b_records) if j not in gstr2b_done]

        for i, pr in enumerate(pr_records):
            if i in pr_done:
                continue
            norm_pr = normalise_invoice_number(pr.invoice_number)
            for j, g in list(live_2b):
                if _norm(g.vendor_gstin) != _norm(pr.vendor_gstin):
                    continue
                if normalise_invoice_number(g.invoice_number) != norm_pr:
                    continue
                if g.invoice_date == pr.invoice_date:
                    continue  # this would have been Pass 1
                pr_done.add(i)
                gstr2b_done.add(j)
                live_2b = [(jj, gg) for jj, gg in live_2b if jj != j]
                yield MatchResult(
                    match_status=MatchStatus.DATE_MISMATCH,
                    pr_ref=_ref(pr),
                    gstr2b_ref=_ref(g),
                    itc_at_risk=pr.itc_eligible_amount,
                    itc_confirmed=Decimal('0'),
                    itc_pending_confirmation=Decimal('0'),
                    mismatch_fields=['invoice_date'],
                    mismatch_details={
                        'pr_date': str(pr.invoice_date),
                        'gstr2b_date': str(g.invoice_date),
                        'days_apart': str(_days_apart(pr.invoice_date, g.invoice_date)),
                    },
                    action_required='Verify invoice date with vendor',
                    requires_human_confirmation=True,
                )
                break

        # ── Pass 2: Fuzzy invoice number ──────────────────────────────────────
        live_2b = [(j, g) for j, g in enumerate(gstr2b_records) if j not in gstr2b_done]

        for i, pr in enumerate(pr_records):
            if i in pr_done:
                continue
            best_score = 0.0
            best: Optional[tuple[int, InvoiceRecord]] = None
            for j, g in live_2b:
                if _norm(g.vendor_gstin) != _norm(pr.vendor_gstin):
                    continue
                if g.invoice_date != pr.invoice_date:
                    continue
                score = fuzzy_invoice_similarity(pr.invoice_number, g.invoice_number)
                if score >= FUZZY_MATCH_THRESHOLD and score > best_score:
                    best_score = score
                    best = (j, g)

            if best is not None:
                j, gstr2b = best
                pr_done.add(i)
                gstr2b_done.add(j)
                live_2b = [(jj, g) for jj, g in live_2b if jj != j]
                yield self._classify_pair(pr, gstr2b, MatchStatus.FUZZY_MATCH)

        # ── Pass 3: Amount reconciliation ─────────────────────────────────────
        live_2b = [(j, g) for j, g in enumerate(gstr2b_records) if j not in gstr2b_done]

        for i, pr in enumerate(pr_records):
            if i in pr_done:
                continue
            best_score = 0.0
            best = None
            for j, g in live_2b:
                if _norm(g.vendor_gstin) != _norm(pr.vendor_gstin):
                    continue
                if abs(pr.total_value - g.total_value) > _AMOUNT_TOLERANCE:
                    continue
                if _days_apart(pr.invoice_date, g.invoice_date) > _DATE_WINDOW_DAYS:
                    continue
                score = fuzzy_invoice_similarity(pr.invoice_number, g.invoice_number)
                if score >= PROBABLE_MATCH_THRESHOLD and score > best_score:
                    best_score = score
                    best = (j, g)

            if best is not None:
                j, gstr2b = best
                pr_done.add(i)
                gstr2b_done.add(j)
                live_2b = [(jj, g) for jj, g in live_2b if jj != j]
                yield MatchResult(
                    match_status=MatchStatus.PROBABLE_MATCH,
                    pr_ref=_ref(pr),
                    gstr2b_ref=_ref(gstr2b),
                    itc_at_risk=Decimal('0'),
                    itc_confirmed=Decimal('0'),
                    itc_pending_confirmation=gstr2b.itc_eligible_amount,
                    mismatch_fields=[],
                    mismatch_details={'similarity_pct': str(round(best_score, 2))},
                    action_required='Human confirmation required before claiming ITC',
                    requires_human_confirmation=True,
                )

        # ── IN_PR_NOT_2B ──────────────────────────────────────────────────────
        for i, pr in enumerate(pr_records):
            if i in pr_done:
                continue
            pr_done.add(i)
            yield MatchResult(
                match_status=MatchStatus.IN_PR_NOT_2B,
                pr_ref=_ref(pr),
                gstr2b_ref=None,
                itc_at_risk=pr.itc_eligible_amount,
                itc_confirmed=Decimal('0'),
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=[],
                mismatch_details={},
                action_required='Contact vendor to file invoice in GSTR-1',
                requires_human_confirmation=False,
            )

        # ── IN_2B_NOT_PR ──────────────────────────────────────────────────────
        for j, g in enumerate(gstr2b_records):
            if j in gstr2b_done:
                continue
            yield MatchResult(
                match_status=MatchStatus.IN_2B_NOT_PR,
                pr_ref=None,
                gstr2b_ref=_ref(g),
                itc_at_risk=Decimal('0'),
                itc_confirmed=Decimal('0'),
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=[],
                mismatch_details={},
                action_required='Check if this invoice should be in your purchase register',
                requires_human_confirmation=False,
            )

    # ── Pair classifier ───────────────────────────────────────────────────────

    def _classify_pair(
        self,
        pr: InvoiceRecord,
        gstr2b: InvoiceRecord,
        base_status: MatchStatus,
    ) -> MatchResult:
        """Determine final status for a structurally matched pair.

        Priority order:
        1. REVERSE_CHARGE — must route to rcm_liability_inr
        2. ITC_BLOCKED — itc_available=False
        3. AMOUNT_MISMATCH — amounts differ beyond tolerance
        4. DIFF_PERCENT — GSTN-flagged percentage difference
        5. PARTIAL_ITC — eligible < total tax
        6. base_status (MATCHED or FUZZY_MATCH)
        """
        if pr.is_reverse_charge or gstr2b.is_reverse_charge:
            return MatchResult(
                match_status=MatchStatus.REVERSE_CHARGE,
                pr_ref=_ref(pr),
                gstr2b_ref=_ref(gstr2b),
                itc_at_risk=Decimal('0'),
                itc_confirmed=Decimal('0'),
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=['is_reverse_charge'],
                mismatch_details={'note': 'RCM — route to rcm_liability_inr'},
                action_required='Account as reverse-charge liability',
                requires_human_confirmation=False,
            )

        if not gstr2b.itc_available:
            return MatchResult(
                match_status=MatchStatus.ITC_BLOCKED,
                pr_ref=_ref(pr),
                gstr2b_ref=_ref(gstr2b),
                itc_at_risk=gstr2b.itc_eligible_amount,
                itc_confirmed=Decimal('0'),
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=['itc_available'],
                mismatch_details={'itc_available': False},
                action_required='ITC blocked — do not claim this credit',
                requires_human_confirmation=False,
            )

        amount_diff = abs(pr.total_value - gstr2b.total_value)
        if amount_diff > _AMOUNT_TOLERANCE:
            return MatchResult(
                match_status=MatchStatus.AMOUNT_MISMATCH,
                pr_ref=_ref(pr),
                gstr2b_ref=_ref(gstr2b),
                itc_at_risk=pr.itc_eligible_amount,
                itc_confirmed=Decimal('0'),
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=['total_value'],
                mismatch_details={
                    'pr_amount': str(pr.total_value),
                    'gstr2b_amount': str(gstr2b.total_value),
                    'difference': str(amount_diff),
                },
                action_required='Reconcile invoice amount with vendor',
                requires_human_confirmation=True,
            )

        if gstr2b.diff_percent is not None:
            return MatchResult(
                match_status=MatchStatus.DIFF_PERCENT,
                pr_ref=_ref(pr),
                gstr2b_ref=_ref(gstr2b),
                itc_at_risk=pr.itc_eligible_amount,
                itc_confirmed=Decimal('0'),
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=['diff_percent'],
                mismatch_details={'diff_percent': str(gstr2b.diff_percent)},
                action_required='Investigate GSTN-flagged percentage difference',
                requires_human_confirmation=True,
            )

        if gstr2b.itc_eligible_amount < gstr2b.total_tax:
            at_risk = gstr2b.total_tax - gstr2b.itc_eligible_amount
            return MatchResult(
                match_status=MatchStatus.PARTIAL_ITC,
                pr_ref=_ref(pr),
                gstr2b_ref=_ref(gstr2b),
                itc_at_risk=at_risk,
                itc_confirmed=gstr2b.itc_eligible_amount,
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=['itc_eligible_amount'],
                mismatch_details={
                    'total_tax': str(gstr2b.total_tax),
                    'eligible': str(gstr2b.itc_eligible_amount),
                    'blocked': str(at_risk),
                },
                action_required='Claim only the eligible ITC portion',
                requires_human_confirmation=False,
            )

        action = (
            'No action required'
            if base_status == MatchStatus.MATCHED
            else 'Verify invoice number format with vendor'
        )
        return MatchResult(
            match_status=base_status,
            pr_ref=_ref(pr),
            gstr2b_ref=_ref(gstr2b),
            itc_at_risk=Decimal('0'),
            itc_confirmed=gstr2b.itc_eligible_amount,
            itc_pending_confirmation=Decimal('0'),
            mismatch_fields=[],
            mismatch_details={},
            action_required=action,
            requires_human_confirmation=False,
        )

    # ── Result builder ────────────────────────────────────────────────────────

    def _build_result(
        self,
        results: list[MatchResult],
        pr_records: list[InvoiceRecord],
        gstr2b_records: list[InvoiceRecord],
    ) -> ReconcileResult:
        def count(status: MatchStatus) -> int:
            return sum(1 for r in results if r.match_status == status)

        itc_safe = sum(r.itc_confirmed for r in results)
        itc_at_risk = sum(r.itc_at_risk for r in results)
        itc_pending = sum(r.itc_pending_confirmation for r in results)

        return ReconcileResult(
            match_results=results,
            matched_count=count(MatchStatus.MATCHED),
            fuzzy_match_count=count(MatchStatus.FUZZY_MATCH),
            probable_match_count=count(MatchStatus.PROBABLE_MATCH),
            in_pr_not_2b_count=count(MatchStatus.IN_PR_NOT_2B),
            in_2b_not_pr_count=count(MatchStatus.IN_2B_NOT_PR),
            amount_mismatch_count=count(MatchStatus.AMOUNT_MISMATCH),
            date_mismatch_count=count(MatchStatus.DATE_MISMATCH),
            gstin_invalid_count=count(MatchStatus.GSTIN_INVALID),
            duplicate_in_pr_count=count(MatchStatus.DUPLICATE_IN_PR),
            total_pr_invoices=len(pr_records),
            total_2b_invoices=len(gstr2b_records),
            itc_safe_inr=itc_safe,
            itc_at_risk_inr=itc_at_risk,
            itc_pending_confirmation_inr=itc_pending,
            rcm_liability_inr=RCMCalculator().calculate(results),
            vendor_summary=VendorScorer().score(results),
            parsing_warnings=[],
        )
