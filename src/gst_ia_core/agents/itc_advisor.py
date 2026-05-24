from __future__ import annotations

import json
import logging
import re
from decimal import Decimal
from typing import Optional

from gst_ia_core.llm_router import LLMRouter
from gst_ia_core.models.enrichment import (
    CONTESTABLE_CODES,
    ITC_DISCLAIMER,
    PERMANENTLY_BLOCKED_CODES,
    REASON_CODE_LOOKUP,
    VALID_RECOVERY_CHANCES,
    ITCBlockExplanation,
    ITCBlockSummaryItem,
)
from gst_ia_core.models.invoice import InvoiceRecord, MatchResult, MatchStatus

logger = logging.getLogger(__name__)


class ITCAdvisor:
    """Batch-explain blocked/restricted ITC invoices with plain-English guidance.

    One LLM call for all blocked invoices. Disclaimer is always overwritten
    by code — the LLM's disclaimer field is never used.
    Layer 1 + Layer 2 + Layer 3 verification apply (higher stakes).
    """

    def __init__(self, router: LLMRouter) -> None:
        self._router = router

    def explain_from_match_results(
        self,
        match_results: list[MatchResult],
        gstr2b_records: list[InvoiceRecord],
        business_type: Optional[str] = None,
    ) -> list[ITCBlockSummaryItem]:
        """Explain all ITC_BLOCKED / PARTIAL_ITC matches. Returns empty list on failure."""
        blocked = [
            m for m in match_results
            if m.match_status in (MatchStatus.ITC_BLOCKED, MatchStatus.PARTIAL_ITC)
        ]
        if not blocked:
            return []

        # Build index of gstr2b records for lookup
        gstr2b_index: dict[str, InvoiceRecord] = {
            r.invoice_number: r for r in gstr2b_records
        }

        items = self._build_batch_items(blocked, gstr2b_index, business_type)
        prompt = self._build_prompt(items)

        raw = self._call_llm(prompt)
        if raw is None:
            return []

        parsed = self._parse_response(raw, len(items))
        if parsed is None:
            # Retry once
            repair = f'Your previous response was invalid.\n\nOriginal request:\n{prompt}\n\nOutput JSON array only.'
            raw2 = self._call_llm(repair)
            parsed = self._parse_response(raw2, len(items)) if raw2 else None

        if parsed is None:
            return []

        return self._build_summary_items(blocked, items, parsed)

    # ── Deterministic pre-processing ─────────────────────────────────────────

    def _build_batch_items(
        self,
        blocked: list[MatchResult],
        gstr2b_index: dict[str, InvoiceRecord],
        business_type: Optional[str],
    ) -> list[dict]:
        items = []
        for m in blocked:
            inv_no = (m.gstr2b_ref.invoice_number if m.gstr2b_ref else
                      m.pr_ref.invoice_number if m.pr_ref else 'unknown')
            vendor_name = m.vendor_name or 'unknown'
            amount_blocked = m.itc_at_risk

            # Derive block reason from mismatch_details or gstr2b record
            block_reason = (
                m.mismatch_details.get('itc_blocked_reason') or
                m.mismatch_details.get('block_reason') or
                'unknown'
            )
            elgblitc = m.mismatch_details.get('elgblitc', 'Blocked')

            # Deterministic claimable amount for restricted ITC
            claimable = None
            rec = gstr2b_index.get(inv_no)
            if elgblitc == 'IGST20' and rec:
                claimable = str(rec.igst * Decimal('0.20'))
            elif elgblitc == 'ITC50' and rec:
                claimable = str(rec.total_tax * Decimal('0.50'))

            is_permanent = block_reason in PERMANENTLY_BLOCKED_CODES
            is_contestable = block_reason in CONTESTABLE_CODES
            lookup_desc = REASON_CODE_LOOKUP.get(block_reason, '')
            known = block_reason in REASON_CODE_LOOKUP

            item = {
                'invoice_number': inv_no,
                'vendor_name': vendor_name,
                'amount_blocked': str(amount_blocked),
                'block_reason_code': block_reason,
                'elgblitc_value': elgblitc,
                'lookup_description': lookup_desc,
                'is_known_code': known,
                'is_permanent_block': is_permanent,
                'is_contestable': is_contestable,
                'claimable_amount': claimable,
                'business_type': business_type,
            }
            items.append(item)
        return items

    # ── Prompt ────────────────────────────────────────────────────────────────

    def _build_prompt(self, items: list[dict]) -> str:
        return (
            'You are advising a CA firm on blocked or restricted GST Input Tax Credit (ITC). '
            'For each invoice below, explain the block in plain English and give a resolution path.\n\n'
            f'Blocked invoices:\n{json.dumps(items, indent=2)}\n\n'
            'Output a JSON array (same order as input) where each element has:\n'
            '- reason_plain_english: plain-language explanation of why ITC is blocked\n'
            '- resolution_path: specific steps to resolve or accept (under 500 characters)\n'
            '- business_type_note: relevant note if business_type was provided, else null\n'
            '- estimated_recovery_chance: one of "high", "medium", "low", "none"\n\n'
            'Do NOT include disclaimer — that field is handled by the system.\n'
            'Output JSON array only — no markdown.'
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
                text = re.sub(r'^```[a-z]*\n?', '', text).rstrip('`').strip()
            return text
        except Exception as exc:
            logger.warning('itc_advisor LLM call failed: %s', exc)
            return None

    # ── Parse and build ───────────────────────────────────────────────────────

    def _parse_response(self, raw: Optional[str], expected: int) -> Optional[list[dict]]:
        if not raw:
            return None
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return None
        if not isinstance(parsed, list) or len(parsed) != expected:
            return None
        return parsed

    def _build_summary_items(
        self,
        blocked: list[MatchResult],
        items: list[dict],
        parsed: list[dict],
    ) -> list[ITCBlockSummaryItem]:
        summary: list[ITCBlockSummaryItem] = []
        for m, pre, llm_out in zip(blocked, items, parsed):
            recovery = llm_out.get('estimated_recovery_chance', 'low')
            if recovery not in VALID_RECOVERY_CHANCES:
                recovery = 'low'

            resolution = (llm_out.get('resolution_path') or '')[:500]
            plain = llm_out.get('reason_plain_english') or pre['lookup_description'] or 'ITC blocked or restricted.'
            biz_note = llm_out.get('business_type_note') or None

            # Determine claimable amounts from pre-processed values
            claimable_str = pre.get('claimable_amount')
            if claimable_str:
                try:
                    claimable = Decimal(claimable_str)
                except Exception:
                    claimable = None
            else:
                claimable = None

            explanation = ITCBlockExplanation(
                reason_plain_english=plain,
                is_permanent_block=pre['is_permanent_block'],
                is_contestable=pre['is_contestable'],
                resolution_path=resolution,
                business_type_note=biz_note,
                estimated_recovery_chance=recovery,
                disclaimer=ITC_DISCLAIMER,  # always hardcoded — overwrite LLM
            )

            inv_no = pre['invoice_number']
            amount = Decimal(pre['amount_blocked']) if pre['amount_blocked'] != 'unknown' else Decimal('0')

            summary.append(ITCBlockSummaryItem(
                vendor_name=pre['vendor_name'],
                invoice_number=inv_no,
                amount_blocked=amount,
                explanation=explanation,
            ))
        return summary
