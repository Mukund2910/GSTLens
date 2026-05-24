from __future__ import annotations

import json
import logging
from typing import Optional

from gst_ia_core.llm_router import LLMRouter
from gst_ia_core.models.enrichment import (
    AUTO_RESOLVABLE_CAUSES,
    ROOT_CAUSE_TAXONOMY,
    MismatchExplanation,
)
from gst_ia_core.models.invoice import MatchResult, MatchStatus
from gst_ia_core.models.vendor import VendorSummary

logger = logging.getLogger(__name__)

_VALID_CONFIDENCES = frozenset({'high', 'medium', 'low'})
_VALID_URGENCIES = frozenset({'immediate', 'this_week', 'next_reconciliation'})


class MismatchExplainer:
    """Batch-diagnose root causes of IN_PR_NOT_2B mismatches via a single LLM call."""

    def __init__(self, router: LLMRouter) -> None:
        self._router = router

    def explain_batch(
        self,
        mismatches: list[MatchResult],
        vendor_summaries: dict[str, VendorSummary],
        all_match_results: list[MatchResult],
    ) -> list[Optional[MismatchExplanation]]:
        """Return one MismatchExplanation per mismatch (same order). None on failure."""
        if not mismatches:
            return []

        hints = self._compute_hints(mismatches, vendor_summaries, all_match_results)
        prompt = self._build_prompt(mismatches, vendor_summaries, hints)

        raw = self._call_llm(prompt)
        if raw is None:
            return [None] * len(mismatches)

        results = self._parse_and_validate(raw, len(mismatches))

        # Retry once if count mismatch or all None
        if results is None or all(r is None for r in results):
            repair = self._build_repair_prompt(prompt, raw)
            raw2 = self._call_llm(repair)
            results = self._parse_and_validate(raw2, len(mismatches)) if raw2 else None

        return results if results is not None else [None] * len(mismatches)

    # ── Deterministic pre-classification ─────────────────────────────────────

    def _compute_hints(
        self,
        mismatches: list[MatchResult],
        vendor_summaries: dict[str, VendorSummary],
        all_match_results: list[MatchResult],
    ) -> list[Optional[str]]:
        hints: list[Optional[str]] = []
        for m in mismatches:
            gstin = m.pr_ref.vendor_gstin if m.pr_ref else ''
            vendor_2b = [
                r for r in all_match_results
                if r.gstr2b_ref and r.gstr2b_ref.vendor_gstin == gstin
            ]
            vs = vendor_summaries.get(gstin)
            vendor_filed_anything = len(vendor_2b) > 0

            if not vendor_filed_anything and vs and vs.risk_tier.value == 'HIGH':
                hints.append('VENDOR_DID_NOT_FILE')
            elif vendor_filed_anything:
                hints.append('INVOICE_NOT_INCLUDED')
            else:
                hints.append(None)
        return hints

    # ── Prompt building ───────────────────────────────────────────────────────

    def _build_prompt(
        self,
        mismatches: list[MatchResult],
        vendor_summaries: dict[str, VendorSummary],
        hints: list[Optional[str]],
    ) -> str:
        items = []
        for i, (m, hint) in enumerate(zip(mismatches, hints)):
            gstin = m.pr_ref.vendor_gstin if m.pr_ref else 'unknown'
            inv_no = m.pr_ref.invoice_number if m.pr_ref else 'unknown'
            vs = vendor_summaries.get(gstin)
            item: dict = {
                'index': i,
                'invoice_number': inv_no,
                'vendor_gstin': gstin,
                'vendor_name': m.vendor_name or 'unknown',
                'itc_at_risk': str(m.itc_at_risk),
                'pre_classification_hint': hint,
                'vendor_match_rate_pct': str(vs.match_rate_pct) if vs else 'unknown',
                'vendor_risk_tier': str(vs.risk_tier) if vs else 'unknown',
            }
            items.append(item)

        taxonomy = ', '.join(sorted(ROOT_CAUSE_TAXONOMY))
        return (
            'You are diagnosing GST reconciliation mismatches for a CA firm. '
            'For each mismatch below, identify the most likely root cause based on '
            'the available data and any pre-classification hints provided.\n\n'
            f'Mismatches:\n{json.dumps(items, indent=2)}\n\n'
            f'Valid root_cause values: {taxonomy}\n\n'
            'Output a JSON array (same order as input) where each element has:\n'
            '- root_cause: one of the valid values above\n'
            '- root_cause_confidence: "high", "medium", or "low"\n'
            '- plain_english_reason: 1-2 sentences, under 200 characters\n'
            '- recommended_action: specific action, under 300 characters\n'
            '- urgency: "immediate", "this_week", or "next_reconciliation"\n\n'
            'Output JSON array only — no markdown, no explanation.'
        )

    def _build_repair_prompt(self, original_prompt: str, bad_output: str) -> str:
        return (
            f'Your previous response was invalid:\n{bad_output}\n\n'
            'Issues: response must be a JSON array with one object per mismatch, '
            'root_cause must be one of the valid taxonomy values.\n\n'
            f'Original request:\n{original_prompt}\n\n'
            'Output JSON array only.'
        )

    # ── LLM call ─────────────────────────────────────────────────────────────

    def _call_llm(self, prompt: str) -> Optional[str]:
        try:
            response = self._router.invoke(
                messages=[{'role': 'user', 'content': prompt}],
                temperature=0.1,
            )
            content = getattr(response, 'content', str(response))
            text = content.strip()
            if text.startswith('```'):
                import re
                text = re.sub(r'^```[a-z]*\n?', '', text).rstrip('`').strip()
            return text
        except Exception as exc:
            logger.warning('mismatch_explainer LLM call failed: %s', exc)
            return None

    # ── Parse and validate ────────────────────────────────────────────────────

    def _parse_and_validate(
        self, raw: Optional[str], expected_count: int
    ) -> Optional[list[Optional[MismatchExplanation]]]:
        if not raw:
            return None
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return None

        if not isinstance(parsed, list) or len(parsed) != expected_count:
            return None

        results: list[Optional[MismatchExplanation]] = []
        for item in parsed:
            results.append(self._build_explanation(item))
        return results

    def _build_explanation(self, item: dict) -> Optional[MismatchExplanation]:
        root_cause = item.get('root_cause', 'UNKNOWN')
        if root_cause not in ROOT_CAUSE_TAXONOMY:
            return None

        confidence = item.get('root_cause_confidence', 'low')
        if confidence not in _VALID_CONFIDENCES:
            confidence = 'low'

        urgency = item.get('urgency', 'this_week')
        if urgency not in _VALID_URGENCIES:
            urgency = 'this_week'

        plain = (item.get('plain_english_reason') or '')[:200]
        action = (item.get('recommended_action') or '')[:300]

        return MismatchExplanation(
            root_cause=root_cause,
            root_cause_confidence=confidence,
            plain_english_reason=plain,
            recommended_action=action,
            urgency=urgency,
            can_auto_resolve=root_cause in AUTO_RESOLVABLE_CAUSES,
        )
