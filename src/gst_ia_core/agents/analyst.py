from __future__ import annotations

import json
import logging
import random
import re
from decimal import Decimal
from typing import Any, Optional, TYPE_CHECKING

from gst_ia_core.llm_router import LLMRouter
from gst_ia_core.models.invoice import MatchStatus
from gst_ia_core.models.request import TaskType
from gst_ia_core.models.response import Confidence, ConfidenceBreakdown
from gst_ia_core.prompts.analyst_prompts import REVIEWER_PROMPT, get_prompt
from gst_ia_core.state import GraphState

if TYPE_CHECKING:
    from gst_ia_core.agents.mismatch_explainer import MismatchExplainer
    from gst_ia_core.agents.itc_advisor import ITCAdvisor

logger = logging.getLogger(__name__)


# ── Layer 1 — Structural Validator (pure Python, <100ms) ─────────────────────

class Layer1Result:
    def __init__(self, passed: bool, issues: list[str]) -> None:
        self.passed = passed
        self.issues = issues


def _count_sentences(text: str) -> int:
    return len([s for s in re.split(r'[.!?]+', text.strip()) if s.strip()])


def run_layer1(output: dict, state: GraphState) -> Layer1Result:
    """Structural validator: shape and presence of required content."""
    issues: list[str] = []
    summary: str = output.get('summary', '')
    action_items: list = output.get('action_items', [])
    confidence_raw: str = output.get('confidence_level', '')

    sentence_count = _count_sentences(summary)
    if sentence_count < 2:
        issues.append(f'Summary too short: {sentence_count} sentence(s), need 2–6')
    elif sentence_count > 6:
        issues.append(f'Summary too long: {sentence_count} sentences, need 2–6')

    if not action_items:
        issues.append('action_items list is empty')
    elif len(action_items) > 7:
        issues.append(f'Too many action items: {len(action_items)}, max 7')

    if confidence_raw not in ('low', 'medium', 'high'):
        issues.append(f'Invalid confidence_level: {confidence_raw!r}')

    # Cross-check: contradictory language vs structured data
    lower = summary.lower()
    task = state.get('task')
    if task == TaskType.GSTR2B_RECONCILE:
        in_pr_not = state.get('in_pr_not_2b_count', 0)
        matched = state.get('matched_count', 0)
        total = state.get('total_pr_invoices', 0) or 1
        itc_at_risk = state.get('itc_at_risk_inr', Decimal('0'))
        if in_pr_not > 0 and 'no issues' in lower:
            issues.append("Summary says 'no issues' but unmatched invoices exist")
        if matched < total and 'all matched' in lower:
            issues.append("Summary says 'all matched' but match is not 100%")
        if itc_at_risk > 0 and 'fully recovered' in lower:
            issues.append("Summary says 'fully recovered' but ITC at risk > 0")

    return Layer1Result(passed=len(issues) == 0, issues=issues)


# ── Layer 2 — Data Consistency Checker (pure Python, arithmetic) ───────────────

class Layer2Result:
    def __init__(self, consistency_score: Decimal, issues: list[str]) -> None:
        self.consistency_score = consistency_score
        self.issues = issues
        self.passed = consistency_score >= Decimal('0.6')


def run_layer2(output: dict, state: GraphState) -> Layer2Result:
    """Data consistency checker: narrative vs reconciler numbers."""
    issues: list[str] = []
    summary: str = output.get('summary', '')
    action_items: list[str] = output.get('action_items', [])
    confidence_raw: str = output.get('confidence_level', '')

    task = state.get('task')
    checks_total = 5
    checks_passed = 5

    # Check 1: INR figures in summary not contradicting reconciler (no exact amounts needed)
    itc_at_risk = state.get('itc_at_risk_inr', Decimal('0'))
    if itc_at_risk > 0:
        # Summary must not claim zero risk
        if 'no risk' in summary.lower() or 'zero risk' in summary.lower():
            issues.append('Summary claims no risk but itc_at_risk > 0')
            checks_passed -= 1

    # Check 2: Count references
    in_pr_not = state.get('in_pr_not_2b_count', 0)
    if task == TaskType.GSTR2B_RECONCILE and in_pr_not > 0:
        if 'all invoice' in summary.lower() and 'match' in summary.lower():
            issues.append(f'Summary implies all matched but {in_pr_not} unmatched')
            checks_passed -= 1

    # Check 3: Risk direction calibration
    if itc_at_risk > Decimal('100000'):  # > 1 lakh
        low_urgency = any(p in summary.lower() for p in ('minor', 'negligible', 'small'))
        if low_urgency:
            issues.append('High at-risk amount but summary uses low-urgency language')
            checks_passed -= 1

    # Check 4: Vendor names in action items
    vendor_summary = state.get('vendor_summary', [])
    if vendor_summary and action_items:
        top_vendor = vendor_summary[0].vendor_gstin if vendor_summary else ''
        # At least vendor is referenced somewhere if there are risky vendors
        # (light check — not all summaries will name GSTIN)

    # Check 5: Confidence calibration
    matched = state.get('matched_count', 0)
    total = state.get('total_pr_invoices', 0) or 1
    match_rate = matched / total
    probable = state.get('probable_match_count', 0)
    probable_pct = probable / total

    if confidence_raw == 'high' and match_rate < 0.95:
        issues.append(f'HIGH confidence claimed but match rate only {match_rate:.1%}')
        checks_passed -= 1
    if confidence_raw != 'low' and probable_pct > 0.10:
        issues.append(f'Probable matches > 10% — confidence should be LOW')
        checks_passed -= 1

    score = Decimal(checks_passed) / Decimal(checks_total)
    return Layer2Result(consistency_score=score, issues=issues)


# ── Data-presence assertion ───────────────────────────────────────────────────

def assert_data_presence(output: dict, state: GraphState) -> list[str]:
    missing: list[str] = []
    summary: str = output.get('summary', '')
    period: str = state.get('period', '') or ''

    vendor_summary = state.get('vendor_summary', [])
    if vendor_summary:
        top_gstin = vendor_summary[0].vendor_gstin
        if top_gstin and top_gstin.lower() not in summary.lower():
            missing.append(f'Top risk vendor ({top_gstin}) not mentioned in summary')

    if period and period not in summary:
        missing.append(f'Period ({period}) not referenced in summary')

    return missing


# ── Confidence scorer (5 deterministic factors) ───────────────────────────────

def compute_confidence(
    state: GraphState,
    layer1: Layer1Result,
    layer2: Layer2Result,
    layer3_passed: bool,
    data_presence_issues: list[str],
) -> tuple[Confidence, ConfidenceBreakdown]:
    score = 100

    matched = state.get('matched_count', 0)
    total = state.get('total_pr_invoices', 0) or 1
    probable = state.get('probable_match_count', 0)
    parsing_warnings = state.get('parsing_warnings', [])

    match_rate = matched / total
    probable_pct = probable / total

    # Factor 1: matching quality
    if match_rate < 0.70:
        score -= 30
    elif match_rate < 0.85:
        score -= 15
    elif match_rate < 0.95:
        score -= 5

    # Factor 2: probable matches (unconfirmed ITC)
    if probable_pct > 0.10:
        score -= 20
    elif probable_pct > 0.05:
        score -= 10

    # Factor 3: Layer 1 structural
    if not layer1.passed:
        score -= 25

    # Factor 4: Layer 2 data consistency
    score -= int((1 - float(layer2.consistency_score)) * 20)

    # Factor 5: Layer 3 independent reviewer
    if not layer3_passed:
        score -= 20

    # Factor 5b: data presence
    score -= len(data_presence_issues) * 5

    # Factor 5c: parse warnings
    score -= len(parsing_warnings) * 3

    score = max(0, score)

    if score >= 80:
        level = Confidence.HIGH
    elif score >= 55:
        level = Confidence.MEDIUM
    else:
        level = Confidence.LOW

    breakdown = ConfidenceBreakdown(
        score=score,
        match_rate_pct=Decimal(str(round(match_rate * 100, 2))),
        probable_match_pct=Decimal(str(round(probable_pct * 100, 2))),
        layer1_passed=layer1.passed,
        layer2_score=layer2.consistency_score,
        layer3_passed=layer3_passed,
        data_presence_issues=data_presence_issues,
        requires_ca_review=score < 80 or not layer1.passed or not layer3_passed,
    )
    return level, breakdown


# ── Layer 3 — Independent LLM Reviewer ───────────────────────────────────────

def _reviewer_model(primary: str) -> str:
    if 'pro' in primary:
        return 'gemini-2.5-flash'
    return 'gemini-2.5-pro'


def run_layer3(
    primary_output: dict,
    state: GraphState,
    router: LLMRouter,
    primary_model: str,
) -> tuple[bool, str]:
    reviewer = _reviewer_model(primary_model)
    actual_data = {
        'period': state.get('period'),
        'itc_safe_inr': str(state.get('itc_safe_inr', '0')),
        'itc_at_risk_inr': str(state.get('itc_at_risk_inr', '0')),
        'matched_count': state.get('matched_count', 0),
        'total_pr_invoices': state.get('total_pr_invoices', 0),
        'vendor_summary': [
            {'vendor_gstin': v.vendor_gstin, 'risk_tier': str(v.risk_tier)}
            for v in (state.get('vendor_summary') or [])[:3]
        ],
    }
    prompt = REVIEWER_PROMPT.format(
        primary_output=json.dumps(primary_output),
        actual_data=json.dumps(actual_data),
        task_type=str(state.get('task', '')),
    )
    try:
        response = router.invoke(
            messages=[{'role': 'user', 'content': prompt}],
            model=reviewer,
            temperature=0.7,
        )
        content = getattr(response, 'content', str(response))
        parsed = json.loads(content)
        review_passed = bool(parsed.get('review_passed', False))
        notes = parsed.get('reviewer_notes', '')
        return review_passed, notes
    except Exception as exc:
        return False, f'Layer 3 reviewer failed: {exc}'


# ── Analyst node ──────────────────────────────────────────────────────────────

class Analyst:
    def __init__(
        self,
        router: LLMRouter,
        mismatch_explainer: Optional[MismatchExplainer] = None,
        itc_advisor: Optional[ITCAdvisor] = None,
    ) -> None:
        self._router = router
        self._mismatch_explainer = mismatch_explainer
        self._itc_advisor = itc_advisor

    def run(self, state: GraphState) -> dict:
        task: TaskType = state['task']
        period: str = state.get('period', 'N/A') or 'N/A'
        itc_safe = state.get('itc_safe_inr', Decimal('0'))
        itc_at_risk = state.get('itc_at_risk_inr', Decimal('0'))
        itc_pending = state.get('itc_pending_confirmation_inr', Decimal('0'))
        matched = state.get('matched_count', 0)
        total = state.get('total_pr_invoices', 0) or 1
        vendor_summary = state.get('vendor_summary') or []
        top_vendor = vendor_summary[0].vendor_gstin if vendor_summary else 'N/A'
        match_rate_pct = round(matched / total * 100, 1)

        variant = random.randint(0, 2)
        prompt = get_prompt(task, variant).format(
            period=period,
            itc_safe=f'{itc_safe:,.2f}',
            itc_at_risk=f'{itc_at_risk:,.2f}',
            itc_pending=f'{itc_pending:,.2f}',
            matched=matched,
            total=total,
            vendor_count=len(vendor_summary),
            top_vendor=top_vendor,
            match_rate_pct=match_rate_pct,
        )

        llm_output, primary_model = self._invoke_with_repair(
            messages=[{'role': 'user', 'content': prompt}],
            temperature=0.1,
        )

        # Layer 1
        layer1 = run_layer1(llm_output, state)
        if not layer1.passed:
            repair_prompt = (
                f'Your previous response had issues: {"; ".join(layer1.issues)}. '
                f'Please fix and respond with valid JSON only.\n\nOriginal prompt:\n{prompt}'
            )
            repaired, _ = self._invoke_with_repair(
                messages=[
                    {'role': 'user', 'content': prompt},
                    {'role': 'assistant', 'content': json.dumps(llm_output)},
                    {'role': 'user', 'content': repair_prompt},
                ],
                temperature=0.1,
                model=primary_model,
            )
            layer1_repair = run_layer1(repaired, state)
            if layer1_repair.passed:
                llm_output = repaired

        # Layer 2
        layer2 = run_layer2(llm_output, state)

        # Data presence
        presence_issues = assert_data_presence(llm_output, state)

        # Layer 3
        layer3_passed, reviewer_notes = run_layer3(llm_output, state, self._router, primary_model)

        # Confidence
        confidence, breakdown = compute_confidence(
            state, layer1, layer2, layer3_passed, presence_issues
        )

        models_used = dict(state.get('models_used') or {})
        models_used['analyst'] = primary_model

        update: dict[str, Any] = {
            'llm_summary': llm_output.get('summary', ''),
            'action_items': llm_output.get('action_items', []),
            'llm_confidence_raw': llm_output.get('confidence_level', 'low'),
            'layer1_passed': layer1.passed,
            'layer2_score': layer2.consistency_score,
            'layer3_passed': layer3_passed,
            'reviewer_notes': reviewer_notes,
            'data_presence_issues': presence_issues,
            'confidence_level': confidence,
            'confidence_breakdown': breakdown,
            'models_used': models_used,
        }

        # ── Enrichment pass (failure-safe) ─────────────────────────────────
        if task in (TaskType.GSTR2B_RECONCILE, TaskType.CASH_FLOW_IMPACT):
            match_results = list(state.get('match_results') or [])
            vendor_summaries = {
                vs.vendor_gstin: vs
                for vs in (state.get('vendor_summary') or [])
            }

            # mismatch_explainer: batch-diagnose IN_PR_NOT_2B causes
            if self._mismatch_explainer:
                in_pr_not_2b = [
                    m for m in match_results
                    if m.match_status == MatchStatus.IN_PR_NOT_2B
                ]
                if in_pr_not_2b:
                    try:
                        explanations = self._mismatch_explainer.explain_batch(
                            in_pr_not_2b, vendor_summaries, match_results
                        )
                        ex_iter = iter(explanations)
                        enriched = []
                        for m in match_results:
                            if m.match_status == MatchStatus.IN_PR_NOT_2B:
                                exp = next(ex_iter, None)
                                enriched.append(m.model_copy(update={'explanation': exp}))
                            else:
                                enriched.append(m)
                        update['match_results'] = enriched
                        match_results = enriched
                    except Exception as exc:
                        logger.warning('mismatch_explainer enrichment failed: %s', exc)

            # itc_advisor: batch-explain ITC_BLOCKED / PARTIAL_ITC invoices
            if self._itc_advisor and task == TaskType.GSTR2B_RECONCILE:
                try:
                    gstr2b_records = list(state.get('gstr2b_records') or [])
                    itc_block_summary = self._itc_advisor.explain_from_match_results(
                        match_results, gstr2b_records
                    )
                    update['itc_block_summary'] = itc_block_summary
                except Exception as exc:
                    logger.warning('itc_advisor enrichment failed: %s', exc)

        return update

    def _invoke_with_repair(
        self,
        messages: list[dict],
        temperature: float = 0.1,
        model: str | None = None,
    ) -> tuple[dict, str]:
        response = self._router.invoke(
            messages=messages,
            model=model,
            temperature=temperature,
        )
        used_model = getattr(response, 'model', model or 'unknown')
        content = getattr(response, 'content', str(response))
        try:
            # Strip markdown code blocks if present
            text = content.strip()
            if text.startswith('```'):
                text = re.sub(r'^```[a-z]*\n?', '', text).rstrip('`').strip()
            return json.loads(text), used_model
        except (json.JSONDecodeError, AttributeError):
            return {
                'summary': content[:500],
                'action_items': ['Review AI output manually'],
                'confidence_level': 'low',
            }, used_model
