from __future__ import annotations

import json
import logging
import re
import unicodedata
from decimal import Decimal
from typing import Literal, Optional

from gst_ia_core.llm_router import LLMRouter
from gst_ia_core.models.enrichment import VendorMessage
from gst_ia_core.models.invoice import MatchResult
from gst_ia_core.models.vendor import RiskTier, VendorSummary

logger = logging.getLogger(__name__)

_TONE_VALID = frozenset({'polite', 'firm', 'urgent'})
_LANG_VALID = frozenset({'en', 'hi'})
_WHATSAPP_MAX_CHARS = 300
_DEVANAGARI_MIN_RATIO = 0.30  # at least 30% of chars must be Devanagari for Hindi
_ITC_DISCLAIMER = 'Consult a qualified CA before taking any action.'


def _devanagari_ratio(text: str) -> float:
    """Fraction of alphabetic characters that are Devanagari script."""
    alpha = [c for c in text if c.isalpha()]
    if not alpha:
        return 0.0
    deva = [c for c in alpha if unicodedata.name(c, '').startswith('DEVANAGARI')]
    return len(deva) / len(alpha)


def _compute_relationship(vendor: Optional[VendorSummary]) -> str:
    if vendor is None:
        return 'occasional'
    if vendor.invoice_count <= 1:
        return 'first_time'
    if vendor.risk_tier == RiskTier.HIGH:
        return 'repeat_offender'
    return 'occasional'


def _compute_urgency(deadline_days: int) -> str:
    if deadline_days <= 3:
        return 'critical'
    if deadline_days <= 7:
        return 'urgent'
    return 'normal'


class VendorCommunicator:
    """Generate tone-appropriate vendor chase messages for IN_PR_NOT_2B mismatches."""

    def __init__(self, router: LLMRouter) -> None:
        self._router = router

    def generate_message(
        self,
        mismatch: MatchResult,
        vendor_summary: Optional[VendorSummary],
        deadline_days: int,
        language: Literal['en', 'hi'] = 'en',
        ca_name: Optional[str] = None,
    ) -> Optional[VendorMessage]:
        """Generate email + WhatsApp message for one IN_PR_NOT_2B mismatch.

        Returns None if generation fails after retries.
        """
        relationship = _compute_relationship(vendor_summary)
        urgency = _compute_urgency(deadline_days)

        inv_no = mismatch.pr_ref.invoice_number if mismatch.pr_ref else 'unknown'
        vendor_gstin = mismatch.pr_ref.vendor_gstin if mismatch.pr_ref else 'unknown'
        amount = mismatch.itc_at_risk

        prompt = self._build_prompt(
            inv_no=inv_no,
            vendor_gstin=vendor_gstin,
            vendor_name=mismatch.vendor_name or 'vendor',
            amount=amount,
            relationship=relationship,
            urgency=urgency,
            deadline_days=deadline_days,
            language=language,
            ca_name=ca_name,
        )

        result = self._call_and_validate(prompt, inv_no, amount, language)

        # Fallback to English if Hindi validation failed
        if result is None and language == 'hi':
            logger.warning('Hindi message failed validation — falling back to English')
            en_prompt = self._build_prompt(
                inv_no=inv_no,
                vendor_gstin=vendor_gstin,
                vendor_name=mismatch.vendor_name or 'vendor',
                amount=amount,
                relationship=relationship,
                urgency=urgency,
                deadline_days=deadline_days,
                language='en',
                ca_name=ca_name,
            )
            result = self._call_and_validate(en_prompt, inv_no, amount, 'en')

        return result

    # ── Prompt construction ───────────────────────────────────────────────────

    def _build_prompt(
        self,
        inv_no: str,
        vendor_gstin: str,
        vendor_name: str,
        amount: Decimal,
        relationship: str,
        urgency: str,
        deadline_days: int,
        language: str,
        ca_name: Optional[str],
    ) -> str:
        sign_off = ca_name or 'Your CA'
        amount_formatted = f'₹{amount:,.2f}'
        lang_instruction = (
            'Write in Hindi (Devanagari script). Use formal "आप" register — never "तुम".'
            if language == 'hi'
            else 'Write all vendor communications in English.'
        )
        tone_guide = {
            'first_time': 'Use a polite, courteous tone — this may be their first oversight.',
            'repeat_offender': 'Use a firm, professional tone — this vendor has a pattern of late filings.',
            'occasional': 'Use a friendly but firm tone.',
        }[relationship]

        urgency_guide = {
            'critical': f'CRITICAL: only {deadline_days} days until the 20th filing deadline. Emphasise the deadline urgently.',
            'urgent': f'Urgent: {deadline_days} days until the 20th filing deadline. Mention the deadline clearly.',
            'normal': f'Remind that the 20th filing deadline is {deadline_days} days away.',
        }[urgency]

        return (
            f'You are drafting a vendor communication on behalf of a CA firm regarding '
            f'a GST filing discrepancy. Write naturally — not like a template.\n\n'
            f'Context:\n'
            f'- Vendor: {vendor_name} ({vendor_gstin})\n'
            f'- Invoice missing from GSTR-2B: {inv_no}\n'
            f'- Amount at risk: {amount_formatted}\n'
            f'- Relationship: {relationship}\n'
            f'- Urgency: {urgency}\n'
            f'- Deadline: {deadline_days} days\n'
            f'- Sign-off: {sign_off}\n\n'
            f'Tone guidance: {tone_guide}\n'
            f'Urgency guidance: {urgency_guide}\n'
            f'{lang_instruction}\n\n'
            f'Do NOT mention "GST-IA", "AI", "artificial intelligence", or "automated system".\n'
            f'The email_body must include invoice number {inv_no} and amount {amount_formatted}.\n'
            f'The whatsapp_body must be under {_WHATSAPP_MAX_CHARS} characters and include invoice number {inv_no}.\n\n'
            f'Output JSON only:\n'
            f'{{"email_subject": "...", "email_body": "...", "whatsapp_body": "...", '
            f'"tone_used": "polite|firm|urgent", "language_used": "{language}"}}'
        )

    # ── LLM call + validation ─────────────────────────────────────────────────

    def _call_and_validate(
        self, prompt: str, inv_no: str, amount: Decimal, language: str
    ) -> Optional[VendorMessage]:
        raw = self._invoke(prompt)
        if raw is None:
            return None

        msg = self._parse(raw)
        if msg is None:
            return None

        issues = self._validate(msg, inv_no, amount, language)
        if issues:
            # Retry once with repair prompt
            repair = (
                f'Your previous response had validation issues: {"; ".join(issues)}\n\n'
                f'Please fix and respond with valid JSON only.\n\n'
                f'Original prompt:\n{prompt}'
            )
            raw2 = self._invoke(repair)
            msg2 = self._parse(raw2) if raw2 else None
            if msg2:
                issues2 = self._validate(msg2, inv_no, amount, language)
                if not issues2:
                    return msg2
            return None  # validation still fails → caller handles fallback

        return msg

    def _invoke(self, prompt: str) -> Optional[str]:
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
            logger.warning('vendor_communicator LLM call failed: %s', exc)
            return None

    def _parse(self, raw: str) -> Optional[VendorMessage]:
        try:
            data = json.loads(raw)
            return VendorMessage(**data)
        except Exception:
            return None

    # ── Validation (Layer 1) ──────────────────────────────────────────────────

    def _validate(
        self,
        msg: VendorMessage,
        inv_no: str,
        amount: Decimal,
        language: str,
    ) -> list[str]:
        issues: list[str] = []

        if inv_no not in msg.email_body:
            issues.append(f'Invoice number {inv_no} missing from email_body')
        if inv_no not in msg.whatsapp_body:
            issues.append(f'Invoice number {inv_no} missing from whatsapp_body')

        amount_str = f'₹{amount:,.2f}'
        # Check for the numeric amount (allow formatting variations)
        amount_digits = str(int(amount))
        if amount_digits not in msg.email_body.replace(',', ''):
            issues.append(f'Amount {amount_str} not found in email_body')

        if len(msg.whatsapp_body) >= _WHATSAPP_MAX_CHARS:
            issues.append(f'whatsapp_body too long: {len(msg.whatsapp_body)} chars (max {_WHATSAPP_MAX_CHARS})')

        if language == 'hi':
            ratio = _devanagari_ratio(msg.email_body + msg.whatsapp_body)
            if ratio < _DEVANAGARI_MIN_RATIO:
                issues.append(f'Devanagari ratio too low: {ratio:.0%} (need ≥{_DEVANAGARI_MIN_RATIO:.0%})')

        forbidden = ['GST-IA', 'AI', 'artificial intelligence', 'automated system']
        combined = msg.email_body + msg.whatsapp_body + msg.email_subject
        for word in forbidden:
            if word.lower() in combined.lower():
                issues.append(f'Forbidden term "{word}" found in output')

        return issues
