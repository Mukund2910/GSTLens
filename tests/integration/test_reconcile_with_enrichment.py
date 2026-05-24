"""Integration tests for Phase 10 Addendum enrichment features.

Verifies that the reconcile pipeline can produce vendor_messages, mismatch explanations,
and itc_block_summary without breaking existing behaviour. Uses fake LLM/Redis.
"""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional
from unittest.mock import MagicMock

import pytest

from gst_ia_core.agents.analyst import Analyst
from gst_ia_core.agents.drafter import Drafter
from gst_ia_core.agents.extractor import Extractor
from gst_ia_core.agents.itc_advisor import ITCAdvisor
from gst_ia_core.agents.mismatch_explainer import MismatchExplainer
from gst_ia_core.agents.result_builder import ResultBuilderNode
from gst_ia_core.agents.vendor_communicator import VendorCommunicator
from gst_ia_core.graph import build_graph
from gst_ia_core.llm_router import LLMRouter
from gst_ia_core.models.enrichment import ITC_DISCLAIMER
from gst_ia_core.models.invoice import MatchResult, MatchStatus
from gst_ia_core.models.request import TaskType
from gst_ia_core.models.response import AnalysisResult, Confidence, ConfidenceBreakdown
from gst_ia_core.models.task_results import ReconcileResult
from gst_ia_core.state import GraphState


# ── Test doubles ─────────────────────────────────────────────────────────────

class FakeRedis:
    def __init__(self) -> None:
        self._store: dict[str, Any] = {}

    def exists(self, key: str) -> int:
        return 1 if key in self._store else 0

    def setex(self, key: str, ttl: int, value: Any) -> None:
        self._store[key] = value

    def get(self, key: str) -> Optional[bytes]:
        return self._store.get(key)

    def delete(self, key: str) -> None:
        self._store.pop(key, None)


class FakeLLMResponse:
    def __init__(self, content: str, model: str = 'gemini-2.5-pro') -> None:
        self.content = content
        self.model = model


ANALYST_JSON = json.dumps({
    'summary': 'Reconciliation completed with mismatches found.',
    'action_items': ['Chase vendor for missing invoices', 'Review blocked ITC'],
    'confidence_level': 'high',
})

REVIEWER_JSON = json.dumps({
    'review_passed': True,
    'reviewer_notes': 'Output consistent with source data.',
})

EXPLAINER_JSON = json.dumps([{
    'root_cause': 'VENDOR_DID_NOT_FILE',
    'root_cause_confidence': 'high',
    'plain_english_reason': 'Vendor has not filed GSTR-1 for this period.',
    'recommended_action': 'Contact vendor to file their GSTR-1 immediately.',
    'urgency': 'immediate',
}])

ITC_ADVISOR_JSON = json.dumps([{
    'reason_plain_english': 'ITC blocked under Section 17(5)(b) — food and beverages.',
    'resolution_path': 'No resolution — permanently blocked under GST law.',
    'business_type_note': None,
    'estimated_recovery_chance': 'none',
}])

VENDOR_MSG_JSON = json.dumps({
    'email_subject': 'Missing Invoice in GSTR-2B',
    'email_body': 'Invoice INV-001 ₹18,000.00 is missing from GSTR-2B. Please file.',
    'whatsapp_body': 'Invoice INV-001 missing. File now.',
    'tone_used': 'polite',
    'language_used': 'en',
})


def _make_multi_purpose_llm():
    """Routes fake responses based on temperature and content patterns."""
    def _llm(*, model: str, messages: list[dict], temperature: float = 0.1, **kwargs: Any) -> FakeLLMResponse:
        if temperature == 0.7:
            return FakeLLMResponse(REVIEWER_JSON, model)
        content = messages[0]['content'] if messages else ''
        if 'diagnosing GST reconciliation' in content:
            return FakeLLMResponse(EXPLAINER_JSON, model)
        if 'blocked or restricted GST Input Tax Credit' in content:
            return FakeLLMResponse(ITC_ADVISOR_JSON, model)
        if 'vendor communication' in content.lower() or 'drafting a vendor' in content.lower():
            return FakeLLMResponse(VENDOR_MSG_JSON, model)
        return FakeLLMResponse(ANALYST_JSON, model)
    return _llm


# ── MismatchExplainer with fake LLM ──────────────────────────────────────────

class TestMismatchExplainerIntegration:
    def test_batch_explains_in_pr_not_2b_mismatches(self):
        from gst_ia_core.models.invoice import InvoiceRecordRef
        router = MagicMock()
        mock_resp = MagicMock()
        mock_resp.content = EXPLAINER_JSON
        router.invoke.return_value = mock_resp

        ref = InvoiceRecordRef(
            raw_source_key='raw:t:j:1',
            vendor_gstin='27AAPFU0939F1ZV',
            invoice_number='INV-001',
            invoice_date=date(2024, 3, 15),
            total_value=Decimal('118000'),
        )
        match = MatchResult(
            match_status=MatchStatus.IN_PR_NOT_2B,
            pr_ref=ref,
            gstr2b_ref=None,
            itc_at_risk=Decimal('18000'),
            itc_confirmed=Decimal('0'),
            itc_pending_confirmation=Decimal('0'),
            mismatch_fields=[],
            mismatch_details={},
            vendor_name='ACME Corp',
            action_required='Chase vendor',
            requires_human_confirmation=False,
        )
        explainer = MismatchExplainer(router)
        results = explainer.explain_batch([match], {}, [match])
        assert len(results) == 1
        assert results[0] is not None
        assert results[0].root_cause == 'VENDOR_DID_NOT_FILE'
        assert results[0].can_auto_resolve is False


# ── ITCAdvisor with fake LLM ──────────────────────────────────────────────────

class TestITCAdvisorIntegration:
    def test_explains_blocked_itc_with_hardcoded_disclaimer(self):
        from gst_ia_core.models.invoice import InvoiceRecord, InvoiceRecordRef, SupplyType
        router = MagicMock()
        mock_resp = MagicMock()
        mock_resp.content = ITC_ADVISOR_JSON
        router.invoke.return_value = mock_resp

        rec = InvoiceRecord(
            source='gstr2b',
            vendor_gstin='27AAPFU0939F1ZV',
            invoice_number='INV-001',
            invoice_date=date(2024, 3, 15),
            supply_type=SupplyType.B2B,
            taxable_value=Decimal('100000'),
            igst=Decimal('18000'),
            cgst=Decimal('0'),
            sgst=Decimal('0'),
            total_tax=Decimal('18000'),
            total_value=Decimal('118000'),
            gst_rate=Decimal('18'),
            itc_available=False,
            itc_eligible_amount=Decimal('0'),
            is_reverse_charge=False,
            itc_blocked_reason='Section 17(5)(b)',
            raw_source_key='raw:t:j:1',
        )
        ref = InvoiceRecordRef(
            raw_source_key='raw:t:j:1',
            vendor_gstin='27AAPFU0939F1ZV',
            invoice_number='INV-001',
            invoice_date=date(2024, 3, 15),
            total_value=Decimal('118000'),
        )
        match = MatchResult(
            match_status=MatchStatus.ITC_BLOCKED,
            gstr2b_ref=ref,
            pr_ref=None,
            itc_at_risk=Decimal('18000'),
            itc_confirmed=Decimal('0'),
            itc_pending_confirmation=Decimal('0'),
            mismatch_fields=[],
            mismatch_details={'itc_blocked_reason': 'Section 17(5)(b)', 'elgblitc': 'Blocked'},
            vendor_name='ACME Corp',
            action_required='Do not claim ITC',
            requires_human_confirmation=False,
        )

        advisor = ITCAdvisor(router)
        results = advisor.explain_from_match_results([match], [rec])
        assert len(results) == 1
        assert results[0].explanation.is_permanent_block is True
        assert results[0].explanation.disclaimer == ITC_DISCLAIMER


# ── ResultBuilderNode with vendor_communicator ────────────────────────────────

class TestResultBuilderNodeIntegration:
    def test_result_builder_node_no_communicator_still_works(self):
        from gst_ia_core.models.invoice import InvoiceRecordRef
        from gst_ia_core.models.request import TaskType

        ref = InvoiceRecordRef(
            raw_source_key='raw:t:j:1',
            vendor_gstin='27AAPFU0939F1ZV',
            invoice_number='INV-001',
            invoice_date=date(2024, 3, 15),
            total_value=Decimal('118000'),
        )
        match = MatchResult(
            match_status=MatchStatus.IN_PR_NOT_2B,
            pr_ref=ref,
            gstr2b_ref=None,
            itc_at_risk=Decimal('18000'),
            itc_confirmed=Decimal('0'),
            itc_pending_confirmation=Decimal('0'),
            mismatch_fields=[],
            mismatch_details={},
            vendor_name='ACME Corp',
            action_required='Chase vendor',
            requires_human_confirmation=False,
        )

        state: GraphState = {  # type: ignore[assignment]
            'task': TaskType.GSTR2B_RECONCILE,
            'correlation_id': 'test-001',
            'validation_passed': True,
            'match_results': [match],
            'matched_count': 0,
            'fuzzy_match_count': 0,
            'probable_match_count': 0,
            'in_pr_not_2b_count': 1,
            'in_2b_not_pr_count': 0,
            'amount_mismatch_count': 0,
            'date_mismatch_count': 0,
            'gstin_invalid_count': 0,
            'duplicate_in_pr_count': 0,
            'total_pr_invoices': 1,
            'total_2b_invoices': 0,
            'itc_safe_inr': Decimal('0'),
            'itc_at_risk_inr': Decimal('18000'),
            'itc_pending_confirmation_inr': Decimal('0'),
            'rcm_liability_inr': Decimal('0'),
            'vendor_summary': [],
            'parsing_warnings': [],
            'llm_summary': 'Test summary.',
            'action_items': ['Action 1'],
            'layer1_passed': True,
            'layer2_score': Decimal('0.9'),
            'layer3_passed': True,
            'confidence_level': Confidence.HIGH,
            'confidence_breakdown': ConfidenceBreakdown(
                score=90,
                match_rate_pct=Decimal('0'),
                probable_match_pct=Decimal('0'),
                layer1_passed=True,
                layer2_score=Decimal('0.9'),
                layer3_passed=True,
                data_presence_issues=[],
                requires_ca_review=False,
            ),
            'started_at_ms': 0.0,
        }

        node = ResultBuilderNode(communicator=None)
        output = node.run(state)
        assert 'final_result' in output
        result: AnalysisResult = output['final_result']
        task_result: ReconcileResult = result.task_result
        assert task_result.vendor_messages == []


    def test_enrichment_fields_in_reconcile_result_default_empty(self):
        """ReconcileResult has empty enrichment fields by default."""
        from gst_ia_core.models.task_results import ReconcileResult
        result = ReconcileResult(
            match_results=[],
            matched_count=0,
            fuzzy_match_count=0,
            probable_match_count=0,
            in_pr_not_2b_count=0,
            in_2b_not_pr_count=0,
            amount_mismatch_count=0,
            date_mismatch_count=0,
            gstin_invalid_count=0,
            duplicate_in_pr_count=0,
            total_pr_invoices=0,
            total_2b_invoices=0,
            itc_safe_inr=Decimal('0'),
            itc_at_risk_inr=Decimal('0'),
            itc_pending_confirmation_inr=Decimal('0'),
            rcm_liability_inr=Decimal('0'),
            vendor_summary=[],
            parsing_warnings=[],
        )
        assert result.vendor_messages == []
        assert result.itc_block_summary == []
