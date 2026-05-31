from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal
from typing import Generator, Optional

from rapidfuzz import fuzz

from gst_ia_core.matching.fuzzy_matcher import (
    FUZZY_MATCH_THRESHOLD,
    PROBABLE_MATCH_THRESHOLD,
    fuzzy_invoice_similarity,
)
from gst_ia_core.matching.gstin_validator import validate_gstin
from gst_ia_core.matching.match_guards import (
    amount_collision_risk,
    check_invoice_number_collision,
    classify_period_mismatch,
    detect_decimal_shift,
)
from gst_ia_core.matching.normaliser import (
    normalise_invoice_number,
    normalise_vendor_name,
)
from gst_ia_core.matching.rcm_calculator import RCMCalculator
from gst_ia_core.matching.vendor_scorer import VendorScorer
from gst_ia_core.models.invoice import (
    InvoiceRecord,
    InvoiceRecordRef,
    MatchResult,
    MatchStatus,
    SupplyType,
)
from gst_ia_core.models.task_results import ReconcileResult

# ── Constants ─────────────────────────────────────────────────────────────────

_AMOUNT_TOLERANCE = Decimal('1')    # ₹1 tolerance for Pass 4 amount check
_DATE_WINDOW_DAYS = 45              # max calendar-day gap for Pass 4
_AMOUNT_PCT_TOLERANCE = Decimal('2')  # 2% tolerance for Pass 2
_VENDOR_NAME_THRESHOLD = 80.0       # Pass 3 vendor name similarity floor
_NAME_INV_THRESHOLD = 80.0          # Pass 3 invoice similarity floor (lower — name already anchors)

logger = logging.getLogger(__name__)

# Supply types eligible for matching against purchase register
_MATCHABLE = frozenset({
    SupplyType.B2B, SupplyType.B2BA, SupplyType.ECO,
    SupplyType.DNR, SupplyType.ITC_REVERSAL,
})
# Supply types that are ITC adjustments, not matched against PR
_CDNR_TYPES = frozenset({SupplyType.CDNR, SupplyType.CDNA})


# ── Helpers ───────────────────────────────────────────────────────────────────

def _ref(record: InvoiceRecord) -> InvoiceRecordRef:
    return InvoiceRecordRef(
        raw_source_key=record.raw_source_key,
        vendor_gstin=record.vendor_gstin,
        invoice_number=record.invoice_number,
        invoice_date=record.invoice_date,
        total_value=record.total_value,
        vendor_name=record.vendor_name,
    )


def _days_apart(d1: date, d2: date) -> int:
    return abs((d1 - d2).days)


def _norm(gstin: str) -> str:
    return gstin.strip().upper()


def _amount_within_pct(a: Decimal, b: Decimal, pct: Decimal) -> bool:
    """True if |a-b| ≤ pct% of the larger value."""
    if a == b:
        return True
    larger = max(abs(a), abs(b))
    if larger == Decimal('0'):
        return True
    return abs(a - b) / larger * 100 <= pct


def _parse_period_ym(period_str: Optional[str]) -> Optional[tuple[int, int]]:
    """Parse '042026' / '04-2026' / '2026-04' → (year, month). Returns None on failure."""
    if not period_str:
        return None
    s = period_str.strip().replace('-', '').replace('/', '')
    if len(s) == 6:
        try:
            if int(s[:2]) <= 12:
                return int(s[2:]), int(s[:2])     # MMYYYY
            return int(s[:4]), int(s[4:])         # YYYYMM
        except ValueError:
            return None
    return None


# ── Engine ────────────────────────────────────────────────────────────────────

class ReconcileEngine:
    """Four-pass GST reconciliation engine.

    Pass 1 — Exact (separator-stripped): GSTIN + normalised InvNo + Date → MATCHED
    Pass 1b — Date-mismatch pre-pass: GSTIN + normalised InvNo + wrong date
    Pass 2 — Fuzzy: GSTIN + InvNo similarity ≥90% + amount within 2% → FUZZY_MATCH
    Pass 3 — Name fallback: vendor name ≥80% + InvNo ≥80% (for no-GSTIN PR rows)
    Pass 4 — Amount fallback: GSTIN + amount ≤₹1 + date ≤45d + InvNo ≥85%

    CDNR/CDNA records are separated before matching and surfaced as cdnr_notes.
    """

    def reconcile(
        self,
        pr_records: list[InvoiceRecord],
        gstr2b_records: list[InvoiceRecord],
        period: Optional[str] = None,
    ) -> ReconcileResult:
        matchable_2b = [r for r in gstr2b_records if r.supply_type in _MATCHABLE]
        cdnr_records  = [r for r in gstr2b_records if r.supply_type in _CDNR_TYPES]
        period_ym = _parse_period_ym(period)
        # Per-call collection of guard anomalies (collision detections etc.)
        self._guard_anomalies: list[dict] = []
        # Per-pass match attribution — investigation aid so the operator can see
        # which pass contributes the most matches before deciding to tune thresholds.
        self._pass_counts: dict[str, int] = {
            'pass_1': 0, 'pass_1b': 0, 'pass_2': 0,
            'pass_3': 0, 'pass_4': 0, 'pass_4b': 0,
        }
        results = list(self._match_generator(pr_records, matchable_2b, period_ym))
        pc = self._pass_counts
        logger.info(
            'reconciliation.pass_breakdown pass_1=%s pass_1b=%s pass_2=%s '
            'pass_3=%s pass_4=%s pass_4b=%s',
            pc['pass_1'], pc['pass_1b'], pc['pass_2'], pc['pass_3'], pc['pass_4'], pc['pass_4b'],
        )
        return self._build_result(results, pr_records, gstr2b_records, cdnr_records, period)

    # ── Main generator ────────────────────────────────────────────────────────

    def _match_generator(
        self,
        pr_records: list[InvoiceRecord],
        gstr2b_records: list[InvoiceRecord],
        period_ym: Optional[tuple[int, int]] = None,
    ) -> Generator[MatchResult, None, None]:

        # ── Pre-flight: detect PR duplicates ─────────────────────────────────
        pr_seen: dict[tuple[str, str], int] = {}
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
                match_basis=None,
            )

        # ── Pre-flight: GSTIN validation ──────────────────────────────────────
        pr_invalid: set[int] = set()
        pr_no_gstin: set[int] = set()  # blank/clearly-invalid GSTIN for Pass 3
        for i, pr in enumerate(pr_records):
            if i in pr_duplicates:
                continue
            raw_gstin = pr.vendor_gstin.strip()
            if not raw_gstin or len(raw_gstin) < 10:
                pr_no_gstin.add(i)  # no GSTIN at all — goes to Pass 3
                continue
            is_valid, reason = validate_gstin(raw_gstin)
            if not is_valid:
                # If it's completely malformed, mark invalid; if it's just checksum off,
                # allow it into Pass 3 as well
                if reason and reason.startswith('wrong_length'):
                    pr_no_gstin.add(i)
                else:
                    pr_invalid.add(i)
                    yield MatchResult(
                        match_status=MatchStatus.GSTIN_INVALID,
                        pr_ref=_ref(pr),
                        gstr2b_ref=None,
                        itc_at_risk=pr.itc_eligible_amount,
                        itc_confirmed=Decimal('0'),
                        itc_pending_confirmation=Decimal('0'),
                        mismatch_fields=['vendor_gstin'],
                        mismatch_details={'invalid_gstin': raw_gstin, 'reason': reason or ''},
                        action_required='Correct vendor GSTIN in purchase register',
                        requires_human_confirmation=False,
                        match_basis=None,
                    )

        # ── Build 2B index for Pass 1 (separator-stripped exact) ─────────────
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

        # ── Pass 1: Exact (separator-stripped) ───────────────────────────────
        for i, pr in enumerate(pr_records):
            if i in pr_done or i in pr_no_gstin:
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
                self._pass_counts['pass_1'] += 1
                yield self._classify_pair(pr, gstr2b, MatchStatus.MATCHED, 'exact')

        # ── Pass 1b: Date-mismatch (exact normalised invoice, wrong date) ─────
        live_2b = [(j, g) for j, g in enumerate(gstr2b_records) if j not in gstr2b_done]

        for i, pr in enumerate(pr_records):
            if i in pr_done or i in pr_no_gstin:
                continue
            norm_pr = normalise_invoice_number(pr.invoice_number)
            for j, g in list(live_2b):
                if _norm(g.vendor_gstin) != _norm(pr.vendor_gstin):
                    continue
                if normalise_invoice_number(g.invoice_number) != norm_pr:
                    continue
                if g.invoice_date == pr.invoice_date:
                    continue
                pr_done.add(i)
                gstr2b_done.add(j)
                live_2b = [(jj, gg) for jj, gg in live_2b if jj != j]
                self._pass_counts['pass_1b'] += 1
                yield MatchResult(
                    match_status=MatchStatus.DATE_MISMATCH,
                    pr_ref=_ref(pr),
                    gstr2b_ref=_ref(g),
                    itc_at_risk=g.total_tax,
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
                    match_basis='exact',
                )
                break

        # ── Pass 2: Fuzzy invoice — GSTIN + similarity ≥90% + amount ±2% ────
        # Date NOT required: real-world PR often records delivery date, 2B has
        # invoice date; removing the date gate catches PT/36/26-27 vs PT/36/2026-27
        live_2b = [(j, g) for j, g in enumerate(gstr2b_records) if j not in gstr2b_done]

        for i, pr in enumerate(pr_records):
            if i in pr_done or i in pr_no_gstin:
                continue
            best_score = 0.0
            best: Optional[tuple[int, InvoiceRecord]] = None
            for j, g in live_2b:
                if _norm(g.vendor_gstin) != _norm(pr.vendor_gstin):
                    continue
                if not _amount_within_pct(pr.total_value, g.total_value, _AMOUNT_PCT_TOLERANCE):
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
                self._pass_counts['pass_2'] += 1
                result = self._classify_pair(pr, gstr2b, MatchStatus.FUZZY_MATCH, 'fuzzy_inv')
                # stamp similarity in mismatch_details for CA review
                result.mismatch_details['similarity_pct'] = str(round(best_score, 1))
                yield result

        # ── Pass 3: Vendor-name fallback (PR rows without valid GSTIN) ────────
        # Covers Tally exports where GSTIN column is blank.
        # Matches on normalised vendor name ≥80% + invoice similarity ≥80%.
        live_2b = [(j, g) for j, g in enumerate(gstr2b_records) if j not in gstr2b_done]

        for i, pr in enumerate(pr_records):
            if i not in pr_no_gstin:
                continue
            if i in pr_done:
                continue
            pr_name_norm = normalise_vendor_name(pr.vendor_name or pr.vendor_gstin)
            if not pr_name_norm:
                continue

            best_combined = 0.0
            best_inv_score = 0.0
            best_name_score = 0.0
            best: Optional[tuple[int, InvoiceRecord]] = None

            for j, g in live_2b:
                g_name_norm = normalise_vendor_name(g.vendor_name or '')
                if not g_name_norm:
                    continue
                name_score = fuzz.token_set_ratio(pr_name_norm, g_name_norm)
                if name_score < _VENDOR_NAME_THRESHOLD:
                    continue
                inv_score = fuzzy_invoice_similarity(pr.invoice_number, g.invoice_number)
                if inv_score < _NAME_INV_THRESHOLD:
                    continue
                combined = (name_score + inv_score) / 2
                if combined > best_combined:
                    best_combined = combined
                    best_inv_score = inv_score
                    best_name_score = name_score
                    best = (j, g)

            if best is not None:
                j, gstr2b = best

                # Pass 3 collision guard: if the same normalised invoice number
                # appears under multiple 2B GSTINs AND the name match isn't very
                # confident, leave as unmatched and surface an anomaly.
                collision_count = check_invoice_number_collision(
                    pr.invoice_number,
                    pr.vendor_name or '',
                    gstr2b_records,
                    normalise_invoice_number,
                )
                if collision_count > 1 and best_name_score < 95.0:
                    self._guard_anomalies.append({
                        'type':     'INVOICE_NUMBER_COLLISION',
                        'severity': 'HIGH',
                        'detail':   (
                            f'Invoice {pr.invoice_number!r} appears under '
                            f'{collision_count} different GSTINs in GSTR-2B. '
                            f'Name match score {best_name_score:.0f}% is insufficient '
                            f'to confirm. Manual review required.'
                        ),
                        'vendor':         pr.vendor_name or '',
                        'invoice_number': pr.invoice_number,
                    })
                    # Do NOT commit — pr_done not updated; falls to IN_PR_NOT_2B later
                    continue

                pr_done.add(i)
                gstr2b_done.add(j)
                live_2b = [(jj, g) for jj, g in live_2b if jj != j]
                self._pass_counts['pass_3'] += 1

                amount_diff = abs(pr.total_value - gstr2b.total_value)

                if best_inv_score >= 95.0 and amount_diff <= _AMOUNT_TOLERANCE:
                    # Tier 1: invoice numbers essentially identical + amounts agree → MATCHED
                    yield MatchResult(
                        match_status=MatchStatus.MATCHED,
                        pr_ref=_ref(pr),
                        gstr2b_ref=_ref(gstr2b),
                        itc_at_risk=Decimal('0'),
                        itc_confirmed=gstr2b.itc_eligible_amount,
                        itc_pending_confirmation=Decimal('0'),
                        mismatch_fields=[],
                        mismatch_details={
                            'match_method': 'name_fallback_exact_inv',
                            'inv_similarity_pct': str(round(best_inv_score, 1)),
                            'name_similarity_pct': str(round(best_name_score, 1)),
                            'note': 'Invoice numbers match; GSTIN absent from PR — add GSTIN to PR',
                        },
                        action_required='Add vendor GSTIN to purchase register',
                        requires_human_confirmation=False,
                        match_basis='name_fallback_exact_inv',
                    )
                elif best_inv_score >= 80.0 and _amount_within_pct(
                    pr.total_value, gstr2b.total_value, _AMOUNT_PCT_TOLERANCE
                ):
                    # Tier 2: invoice numbers close + amounts within 2% → FUZZY_MATCH
                    yield MatchResult(
                        match_status=MatchStatus.FUZZY_MATCH,
                        pr_ref=_ref(pr),
                        gstr2b_ref=_ref(gstr2b),
                        itc_at_risk=Decimal('0'),
                        itc_confirmed=gstr2b.itc_eligible_amount,
                        itc_pending_confirmation=Decimal('0'),
                        mismatch_fields=['vendor_gstin'],
                        mismatch_details={
                            'match_method': 'name_fallback_fuzzy_inv',
                            'inv_similarity_pct': str(round(best_inv_score, 1)),
                            'name_similarity_pct': str(round(best_name_score, 1)),
                            'note': 'Invoice numbers close; GSTIN absent from PR',
                        },
                        action_required='Verify invoice and add vendor GSTIN to purchase register',
                        requires_human_confirmation=True,
                        match_basis='name_fallback_fuzzy_inv',
                    )
                else:
                    # Tier 3: name anchors match but invoice/amount uncertain → PROBABLE_MATCH
                    yield MatchResult(
                        match_status=MatchStatus.PROBABLE_MATCH,
                        pr_ref=_ref(pr),
                        gstr2b_ref=_ref(gstr2b),
                        itc_at_risk=Decimal('0'),
                        itc_confirmed=Decimal('0'),
                        itc_pending_confirmation=gstr2b.itc_eligible_amount,
                        mismatch_fields=['vendor_gstin'],
                        mismatch_details={
                            'match_method': 'vendor_name_fallback',
                            'inv_similarity_pct': str(round(best_inv_score, 1)),
                            'name_similarity_pct': str(round(best_name_score, 1)),
                            'pr_name': pr.vendor_name or '',
                            'gstr2b_name': gstr2b.vendor_name or '',
                            'gstr2b_gstin': gstr2b.vendor_gstin,
                        },
                        action_required='Add vendor GSTIN to purchase register and confirm match',
                        requires_human_confirmation=True,
                        match_basis='name_fallback',
                    )

        # ── Pass 4: Amount fallback (GSTIN + amount ≤₹1 + date ≤45d + inv ≥85%)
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
                self._pass_counts['pass_4'] += 1
                yield MatchResult(
                    match_status=MatchStatus.PROBABLE_MATCH,
                    pr_ref=_ref(pr),
                    gstr2b_ref=_ref(gstr2b),
                    itc_at_risk=Decimal('0'),
                    itc_confirmed=Decimal('0'),
                    itc_pending_confirmation=gstr2b.itc_eligible_amount,
                    mismatch_fields=[],
                    mismatch_details={
                        'match_method': 'amount_fallback',
                        'similarity_pct': str(round(best_score, 2)),
                    },
                    action_required='Human confirmation required before claiming ITC',
                    requires_human_confirmation=True,
                    match_basis='amount_fallback',
                )

        # ── Pass 4b: Amount-only fallback ─────────────────────────────────────
        # (a) PR has GSTIN: exact GSTIN + amount ≤₹1 + date ≤45d (Tally voucher vs supplier inv)
        # (b) PR has NO GSTIN: vendor name ≥75% + amount ≤₹1 + date ≤45d (AKG-style mismatches)
        live_2b = [(j, g) for j, g in enumerate(gstr2b_records) if j not in gstr2b_done]

        for i, pr in enumerate(pr_records):
            if i in pr_done:
                continue
            best_4b: Optional[tuple[int, InvoiceRecord]] = None
            best_days_4b = 999
            is_no_gstin = i in pr_no_gstin
            pr_name_norm_4b = normalise_vendor_name(pr.vendor_name or '') if is_no_gstin else ''

            for j, g in live_2b:
                if is_no_gstin:
                    if not pr_name_norm_4b:
                        continue
                    g_name_norm = normalise_vendor_name(g.vendor_name or '')
                    if not g_name_norm:
                        continue
                    if fuzz.token_set_ratio(pr_name_norm_4b, g_name_norm) < 75:
                        continue
                else:
                    if _norm(g.vendor_gstin) != _norm(pr.vendor_gstin):
                        continue

                if abs(pr.total_value - g.total_value) > _AMOUNT_TOLERANCE:
                    continue
                days = _days_apart(pr.invoice_date, g.invoice_date)
                if days > _DATE_WINDOW_DAYS:
                    continue
                if best_4b is None or days < best_days_4b:
                    best_4b = (j, g)
                    best_days_4b = days

            if best_4b is not None:
                j, gstr2b = best_4b
                pr_done.add(i)
                gstr2b_done.add(j)
                live_2b = [(jj, g) for jj, g in live_2b if jj != j]
                self._pass_counts['pass_4b'] += 1
                match_method = 'amount_name_only' if is_no_gstin else 'amount_gstin_only'

                base_note = (
                    'Matched on vendor name + amount. Add GSTIN to PR.'
                    if is_no_gstin else
                    'Invoice numbers differ — likely Tally voucher no. vs supplier invoice no.'
                )
                details = {
                    'match_method': match_method,
                    'pr_invoice': pr.invoice_number,
                    'gstr2b_invoice': gstr2b.invoice_number,
                    'note': base_note,
                }

                # Pass 4b collision guard: when the amount is non-distinctive,
                # flag for manual review.
                if amount_collision_risk(pr, gstr2b, pr_records, gstr2b_records):
                    details['amount_collision_risk'] = 'true'
                    details['note'] = (
                        base_note + ' [WARNING] Several other invoices share this '
                        'amount — manual review required.'
                    )

                yield MatchResult(
                    match_status=MatchStatus.PROBABLE_MATCH,
                    pr_ref=_ref(pr),
                    gstr2b_ref=_ref(gstr2b),
                    itc_at_risk=Decimal('0'),
                    itc_confirmed=Decimal('0'),
                    itc_pending_confirmation=gstr2b.itc_eligible_amount,
                    mismatch_fields=['invoice_number'] + (['vendor_gstin'] if is_no_gstin else []),
                    mismatch_details=details,
                    action_required='Confirm invoice number with vendor before claiming ITC',
                    requires_human_confirmation=True,
                    match_basis=match_method,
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
                match_basis=None,
            )

        # ── IN_2B_NOT_PR ──────────────────────────────────────────────────────
        for j, g in enumerate(gstr2b_records):
            if j in gstr2b_done:
                continue
            details: dict = {}
            if period_ym is not None:
                py, pm = period_ym
                details['period_classification'] = classify_period_mismatch(g, py, pm)
            yield MatchResult(
                match_status=MatchStatus.IN_2B_NOT_PR,
                pr_ref=None,
                gstr2b_ref=_ref(g),
                itc_at_risk=Decimal('0'),
                itc_confirmed=Decimal('0'),
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=[],
                mismatch_details=details,
                action_required='Check if this invoice should be in your purchase register',
                requires_human_confirmation=False,
                match_basis=None,
            )

    # ── Pair classifier ───────────────────────────────────────────────────────

    def _classify_pair(
        self,
        pr: InvoiceRecord,
        gstr2b: InvoiceRecord,
        base_status: MatchStatus,
        match_basis: str,
    ) -> MatchResult:
        if pr.is_reverse_charge or gstr2b.is_reverse_charge:
            return MatchResult(
                match_status=MatchStatus.REVERSE_CHARGE,
                pr_ref=_ref(pr), gstr2b_ref=_ref(gstr2b),
                itc_at_risk=Decimal('0'), itc_confirmed=Decimal('0'),
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=['is_reverse_charge'],
                mismatch_details={'note': 'RCM — route to rcm_liability_inr'},
                action_required='Account as reverse-charge liability',
                requires_human_confirmation=False,
                match_basis=match_basis,
            )

        if not gstr2b.itc_available:
            return MatchResult(
                match_status=MatchStatus.ITC_BLOCKED,
                pr_ref=_ref(pr), gstr2b_ref=_ref(gstr2b),
                itc_at_risk=gstr2b.total_tax, itc_confirmed=Decimal('0'),
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=['itc_available'],
                mismatch_details={
                    'itc_available': False,
                    'reason': gstr2b.itc_blocked_reason or 'ITC_NOT_AVAILABLE',
                },
                action_required='ITC blocked — do not claim this credit',
                requires_human_confirmation=False,
                match_basis=match_basis,
            )

        amount_diff = abs(pr.total_tax - gstr2b.total_tax)
        if amount_diff > _AMOUNT_TOLERANCE:
            return MatchResult(
                match_status=MatchStatus.AMOUNT_MISMATCH,
                pr_ref=_ref(pr), gstr2b_ref=_ref(gstr2b),
                itc_at_risk=gstr2b.total_tax, itc_confirmed=Decimal('0'),
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=['total_tax'],
                mismatch_details={
                    'pr_amount': str(pr.total_tax),
                    'gstr2b_amount': str(gstr2b.total_tax),
                    'difference': str(amount_diff),
                },
                action_required='Reconcile invoice amount with vendor',
                requires_human_confirmation=True,
                match_basis=match_basis,
            )

        if gstr2b.diff_percent is not None:
            return MatchResult(
                match_status=MatchStatus.DIFF_PERCENT,
                pr_ref=_ref(pr), gstr2b_ref=_ref(gstr2b),
                itc_at_risk=pr.itc_eligible_amount, itc_confirmed=Decimal('0'),
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=['diff_percent'],
                mismatch_details={'diff_percent': str(gstr2b.diff_percent)},
                action_required='Investigate GSTN-flagged percentage difference',
                requires_human_confirmation=True,
                match_basis=match_basis,
            )

        if gstr2b.itc_eligible_amount < gstr2b.total_tax:
            at_risk = gstr2b.total_tax - gstr2b.itc_eligible_amount
            return MatchResult(
                match_status=MatchStatus.PARTIAL_ITC,
                pr_ref=_ref(pr), gstr2b_ref=_ref(gstr2b),
                itc_at_risk=at_risk, itc_confirmed=gstr2b.itc_eligible_amount,
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=['itc_eligible_amount'],
                mismatch_details={
                    'total_tax': str(gstr2b.total_tax),
                    'eligible': str(gstr2b.itc_eligible_amount),
                    'blocked': str(at_risk),
                },
                action_required='Claim only the eligible ITC portion',
                requires_human_confirmation=False,
                match_basis=match_basis,
            )

        # Decimal-shift guard — catches 10× / 100× data-entry errors that slipped
        # past the total_tax mismatch check (taxable shifted but tax happens to match).
        is_shift, correct_amount = detect_decimal_shift(pr, gstr2b)
        if is_shift:
            return MatchResult(
                match_status=MatchStatus.AMOUNT_MISMATCH,
                pr_ref=_ref(pr), gstr2b_ref=_ref(gstr2b),
                itc_at_risk=gstr2b.total_tax, itc_confirmed=Decimal('0'),
                itc_pending_confirmation=Decimal('0'),
                mismatch_fields=['total_value'],
                mismatch_details={
                    'pr_amount': str(pr.total_value),
                    'gstr2b_amount': str(gstr2b.total_value),
                    'correct_amount': str(correct_amount),
                    'note': 'Possible 10× data entry error',
                },
                action_required='Verify amount — likely decimal-shift typo in PR',
                requires_human_confirmation=True,
                match_basis=match_basis,
            )

        action = (
            'No action required'
            if base_status == MatchStatus.MATCHED
            else 'Verify invoice number format with vendor'
        )
        return MatchResult(
            match_status=base_status,
            pr_ref=_ref(pr), gstr2b_ref=_ref(gstr2b),
            itc_at_risk=Decimal('0'), itc_confirmed=gstr2b.itc_eligible_amount,
            itc_pending_confirmation=Decimal('0'),
            mismatch_fields=[],
            mismatch_details={},
            action_required=action,
            requires_human_confirmation=False,
            match_basis=match_basis,
        )

    # ── Result builder ────────────────────────────────────────────────────────

    def _build_result(
        self,
        results: list[MatchResult],
        pr_records: list[InvoiceRecord],
        gstr2b_records: list[InvoiceRecord],
        cdnr_records: list[InvoiceRecord],
        period: Optional[str],
    ) -> ReconcileResult:
        from gst_ia_core.matching.anomaly_detector import AnomalyDetector
        from gst_ia_core.models.task_results import CDNRNote, AnomalyFlag

        def count(status: MatchStatus) -> int:
            return sum(1 for r in results if r.match_status == status)

        itc_safe = sum(r.itc_confirmed for r in results)
        itc_at_risk = sum(r.itc_at_risk for r in results)
        itc_pending = sum(r.itc_pending_confirmation for r in results)
        itc_blocked = sum(
            r.itc_at_risk for r in results if r.match_status == MatchStatus.ITC_BLOCKED
        )

        # ── Build CDNR notes and adjust safe ITC ─────────────────────────────
        cdnr_notes: list[CDNRNote] = []
        for r in cdnr_records:
            # Credit notes (CDNR/CDNA) always reduce ITC; debit notes (DNR) always increase.
            # Do NOT use itc_available — the portal sets itc_available=True on valid credit
            # notes (meaning the reduction IS valid), which is opposite to what we need here.
            is_credit = r.supply_type in (SupplyType.CDNR, SupplyType.CDNA)
            itc_impact = -r.total_tax if is_credit else r.total_tax
            cdnr_notes.append(CDNRNote(
                supplier_gstin=r.vendor_gstin,
                supplier_name=r.vendor_name or '',
                note_number=r.invoice_number,
                note_date=r.invoice_date,
                note_type='CREDIT' if is_credit else 'DEBIT',
                taxable_value=r.taxable_value,
                igst=r.igst, cgst=r.cgst, sgst=r.sgst,
                itc_impact=itc_impact,
            ))

        cdnr_net = sum(n.itc_impact for n in cdnr_notes) if cdnr_notes else Decimal('0')
        # Safe ITC = confirmed from B2B matches + net CDNR adjustments
        itc_safe_net = itc_safe + cdnr_net

        # ── Permanent operational diagnostic (Ch 9 ITC summary breakdown) ─────
        # Lets an operator see the full ITC computation without reading code.
        # Do NOT remove — this is intentional production logging.
        logger.info(
            'reconciliation.itc_summary '
            'itc_confirmed_gross=%s cdnr_impact=%s itc_safe_net=%s itc_at_risk=%s '
            'itc_pending=%s matched=%s fuzzy=%s probable=%s in_pr_not_2b=%s in_2b_not_pr=%s',
            itc_safe, cdnr_net, itc_safe_net, itc_at_risk, itc_pending,
            count(MatchStatus.MATCHED), count(MatchStatus.FUZZY_MATCH),
            count(MatchStatus.PROBABLE_MATCH), count(MatchStatus.IN_PR_NOT_2B),
            count(MatchStatus.IN_2B_NOT_PR),
        )

        # ── Anomaly detection ─────────────────────────────────────────────────
        anomaly_log: list[AnomalyFlag] = []
        if gstr2b_records or pr_records:
            try:
                anomaly_log = AnomalyDetector().detect(gstr2b_records, period or '', pr_records)
            except Exception:
                pass  # anomaly detection is best-effort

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
            itc_safe_inr=itc_safe_net,
            itc_at_risk_inr=itc_at_risk,
            itc_pending_confirmation_inr=itc_pending,
            itc_blocked_inr=itc_blocked,
            cdnr_net_inr=cdnr_net,
            cdnr_notes=cdnr_notes,
            anomaly_log=anomaly_log,
            rcm_liability_inr=RCMCalculator().calculate(results),
            vendor_summary=VendorScorer().score(results),
            parsing_warnings=[],
        )
