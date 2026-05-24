from __future__ import annotations

from gst_ia_core.matching.engine import ReconcileEngine as MatchingEngine
from gst_ia_core.models.invoice import InvoiceRecord
from gst_ia_core.state import GraphState

_engine = MatchingEngine()


def run_reconciler(state: GraphState) -> dict:
    """Node 4a: three-pass matching via ReconcileEngine, propagate all computed totals."""
    pr: list[InvoiceRecord] = state.get('pr_records', [])
    gstr2b: list[InvoiceRecord] = state.get('gstr2b_records', [])

    # Engine signature: reconcile(pr_records, gstr2b_records) -> ReconcileResult
    result = _engine.reconcile(pr, gstr2b)

    return {
        'match_results':                 result.match_results,
        'matched_count':                 result.matched_count,
        'fuzzy_match_count':             result.fuzzy_match_count,
        'probable_match_count':          result.probable_match_count,
        'in_pr_not_2b_count':            result.in_pr_not_2b_count,
        'in_2b_not_pr_count':            result.in_2b_not_pr_count,
        'amount_mismatch_count':         result.amount_mismatch_count,
        'date_mismatch_count':           result.date_mismatch_count,
        'gstin_invalid_count':           result.gstin_invalid_count,
        'duplicate_in_pr_count':         result.duplicate_in_pr_count,
        'total_pr_invoices':             result.total_pr_invoices,
        'total_2b_invoices':             result.total_2b_invoices,
        'itc_safe_inr':                  result.itc_safe_inr,
        'itc_at_risk_inr':               result.itc_at_risk_inr,
        'itc_pending_confirmation_inr':  result.itc_pending_confirmation_inr,
        'rcm_liability_inr':             result.rcm_liability_inr,
        'vendor_summary':                result.vendor_summary,
    }
