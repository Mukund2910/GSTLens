"""Regression tests for the analyst validation layers (Layers 1–3).

These lock the fixes for:
  - Sentence counter splitting on decimal points (Layer 1).
  - Layer 3 reviewer being fed an incomplete data context.
  - Layer 2 language/confidence calibration check.
  - Layer 1 deterministic confidence-overclaim guard.
"""
from __future__ import annotations

from decimal import Decimal

from gst_ia_core.agents.analyst import (
    _count_sentences,
    data_justified_confidence,
    run_layer1,
    run_layer2,
    run_layer3,
)
from gst_ia_core.models.request import TaskType


# ── Issue 1 — sentence counter ────────────────────────────────────────────────

def test_count_sentences_ignores_decimal_points():
    # The decimal point inside the amount must NOT split into extra sentences.
    assert _count_sentences('The total is ₹1,71,391.01. Action required.') == 2


def test_layer1_passes_for_genuine_four_sentence_summary():
    output = {
        'summary': (
            'The reconciliation for the period is complete. '
            'Most invoices matched cleanly against GSTR-2B. '
            'A small number need vendor follow-up. '
            'The total exposure is ₹1,71,391.01 pending review.'
        ),
        'action_items': ['Follow up with vendors', 'Review pending invoices'],
        'confidence_level': 'LOW',
    }
    state = {'task': TaskType.GSTR2B_RECONCILE, 'total_pr_invoices': 100, 'matched_count': 95}
    result = run_layer1(output, state)
    assert result.issues == [], result.issues
    assert result.passed


# ── Issue 2 — Layer 3 reviewer context ────────────────────────────────────────

class _FakeResp:
    def __init__(self, content: str) -> None:
        self.content = content


class _CapturingRouter:
    """Records the prompt it is handed and returns a fixed JSON body."""

    def __init__(self, content: str) -> None:
        self._content = content
        self.last_prompt: str | None = None

    def invoke(self, messages, model=None, temperature=0.7, **kw):  # noqa: ANN001
        self.last_prompt = messages[0]['content']
        return _FakeResp(self._content)


def test_layer3_prompt_includes_all_itc_totals_and_counts():
    router = _CapturingRouter('{"review_passed": true, "reviewer_notes": ""}')
    state = {
        'task': TaskType.GSTR2B_RECONCILE,
        'period': '032026',
        'itc_safe_inr': Decimal('1592812.42'),
        'itc_at_risk_inr': Decimal('171391.01'),
        'itc_pending_confirmation_inr': Decimal('57614.06'),
        'matched_count': 130,
        'fuzzy_match_count': 4,
        'probable_match_count': 5,
        'in_pr_not_2b_count': 6,
        'in_2b_not_pr_count': 7,
        'total_pr_invoices': 150,
    }
    passed, _notes = run_layer3({'summary': 's'}, state, router, 'gemini-2.5-flash')

    prompt = router.last_prompt or ''
    # The pending figure the reviewer previously called a "hallucination" must be present.
    assert '57614.06' in prompt
    for field in (
        'itc_pending_confirmation_inr', 'probable_match_count',
        'fuzzy_match_count', 'in_2b_not_pr_count',
    ):
        assert field in prompt, f'{field} missing from reviewer context'
    assert passed is True


def test_layer3_malformed_output_does_not_crash():
    router = _CapturingRouter('not json at all')
    passed, notes = run_layer3({'summary': 's'}, {'task': TaskType.GSTR2B_RECONCILE},
                               router, 'gemini-2.5-flash')
    assert passed is False
    assert 'not completed' in notes.lower()


def test_layer3_prompt_uses_system_computed_confidence():
    # The reviewer must be shown the SYSTEM confidence, not the LLM's self-report.
    router = _CapturingRouter('{"review_passed": true, "reviewer_notes": ""}')
    run_layer3(
        {'summary': 's', 'confidence_level': 'LOW'},  # LLM self-reported LOW
        {'task': TaskType.GSTR2B_RECONCILE},
        router, 'gemini-2.5-flash',
        system_confidence_level='MEDIUM', system_confidence_score=72,
    )
    prompt = router.last_prompt or ''
    assert 'MEDIUM (72/100)' in prompt
    # The reviewer prompt must distinguish inference from hallucination.
    assert 'WHAT IS NOT A HALLUCINATION' in prompt
    assert 'highest-risk' in prompt


# ── Issue 3 / Layer 2 — language calibration ──────────────────────────────────

def test_layer2_flags_positive_language_with_probable_matches():
    output = {
        'summary': 'A strong match rate was achieved this period. Minor follow-up remains.',
        'action_items': ['Review'],
        'confidence_level': 'low',
    }
    state = {
        'task': TaskType.GSTR2B_RECONCILE,
        'matched_count': 90,
        'total_pr_invoices': 100,
        'probable_match_count': 10,  # 10% > 5%
        'in_2b_not_pr_count': 0,
        'itc_at_risk_inr': Decimal('0'),
    }
    result = run_layer2(output, state)
    assert any('Calibration mismatch' in i for i in result.issues), result.issues


# ── Issue 6 — confidence calibration / overclaim guard ────────────────────────

def test_data_justified_confidence_low_for_mixed_data():
    state = {
        'matched_count': 88, 'total_pr_invoices': 100,
        'probable_match_count': 5, 'fuzzy_match_count': 0,
        'in_pr_not_2b_count': 0, 'in_2b_not_pr_count': 7,
        'itc_at_risk_inr': Decimal('10000'),
    }
    assert data_justified_confidence(state) == 'low'


def test_data_justified_confidence_high_only_when_perfect():
    perfect = {
        'matched_count': 100, 'total_pr_invoices': 100,
        'probable_match_count': 0, 'fuzzy_match_count': 0,
        'in_pr_not_2b_count': 0, 'in_2b_not_pr_count': 0,
        'itc_at_risk_inr': Decimal('0'),
    }
    assert data_justified_confidence(perfect) == 'high'


def test_data_justified_confidence_medium_band():
    state = {
        'matched_count': 96, 'total_pr_invoices': 100,
        'probable_match_count': 1, 'fuzzy_match_count': 0,
        'in_pr_not_2b_count': 0, 'in_2b_not_pr_count': 0,
        'itc_at_risk_inr': Decimal('0'),
    }
    assert data_justified_confidence(state) == 'medium'


def test_layer1_flags_confidence_overclaim():
    output = {
        'summary': (
            'The reconciliation is complete for the period. '
            'Several invoices require attention before filing.'
        ),
        'action_items': ['Review the flagged invoices'],
        'confidence_level': 'HIGH',  # data below justifies only LOW
    }
    state = {
        'task': TaskType.GSTR2B_RECONCILE,
        'matched_count': 88, 'total_pr_invoices': 100,
        'probable_match_count': 5, 'fuzzy_match_count': 0,
        'in_pr_not_2b_count': 0, 'in_2b_not_pr_count': 7,
        'itc_at_risk_inr': Decimal('10000'),
    }
    result = run_layer1(output, state)
    assert any('Confidence overclaimed' in i for i in result.issues), result.issues
    assert not result.passed
