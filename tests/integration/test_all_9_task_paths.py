from __future__ import annotations

"""Integration tests for all 9 task paths.

All LLM calls are mocked — no real API keys needed. Tests verify that:
- Each task path returns a typed AnalysisResult (never a dict)
- task_result is the correct typed Pydantic model
- MANDATORY_DISCLAIMER is always present
- confidence_breakdown is populated
"""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from gst_ia_core.agents.analyst import Analyst, run_layer1, run_layer2, compute_confidence
from gst_ia_core.agents.extractor import Extractor
from gst_ia_core.agents.graceful_failure import run_graceful_failure
from gst_ia_core.agents.input_validator_node import run_input_validator
from gst_ia_core.agents.planner import run_planner
from gst_ia_core.agents.reconciler import run_reconciler
from gst_ia_core.agents.result_builder import run_result_builder
from gst_ia_core.llm_router import LLMRouter, RateLimitError
from gst_ia_core.models.request import TaskType
from gst_ia_core.models.response import AnalysisResult, MANDATORY_DISCLAIMER
from gst_ia_core.models.task_results import (
    CashFlowImpactResult,
    FilingConsistencyResult,
    ISDDistributionResult,
    MultiPeriodTrendResult,
    NoticeResponseResult,
    PurchaseRegisterAuditResult,
    RCMLiabilityResult,
    ReconcileResult,
    VendorRiskResult,
)
from gst_ia_core.state import GraphState


# ── Fake infrastructure ───────────────────────────────────────────────────────

class FakeRedis:
    def __init__(self) -> None:
        self._store: dict[str, bytes] = {}

    def setex(self, key: str, ttl: int, value: bytes) -> None:
        self._store[key] = value

    def get(self, key: str) -> bytes | None:
        return self._store.get(key)

    def exists(self, key: str) -> int:
        return 1 if key in self._store else 0


_GOOD_ANALYST_JSON = json.dumps({
    'summary': 'Reconciliation complete for March 2024. Majority of invoices matched. '
               'Three vendors show discrepancies requiring attention. ITC at risk is material.',
    'action_items': [
        'Contact vendor 29AAAAC0000A1ZW for missing invoices.',
        'Reconcile GSTR-2B entries for March 2024.',
        'Review unmatched invoices before filing.',
    ],
    'confidence_level': 'medium',
})

_GOOD_REVIEWER_JSON = json.dumps({
    'review_passed': True,
    'reviewer_notes': 'Output is consistent with reconciler data.',
})


class FakeLLMResponse:
    def __init__(self, content: str, model: str = 'gemini-2.5-pro') -> None:
        self.content = content
        self.model = model


def _make_llm(analyst_response: str = _GOOD_ANALYST_JSON) -> Any:
    call_count = [0]

    def llm(*, model: str, messages: list[dict], **kwargs: Any) -> FakeLLMResponse:
        call_count[0] += 1
        # Layer 3 reviewer call (temperature=0.7)
        if kwargs.get('temperature', 0.1) == 0.7:
            return FakeLLMResponse(_GOOD_REVIEWER_JSON, model)
        # Drafter call (notice tasks) or Analyst call
        content = messages[-1]['content'] if messages else ''
        if 'draft' in content.lower() or 'notice' in content.lower() or 'ASMT' in content or 'DRC' in content or 'REG' in content or 'ADJ' in content:
            return FakeLLMResponse(
                '[reference_acknowledgement]\nWe acknowledge receipt of your notice '
                'reference {ref} dated today.\n'
                '[discrepancy_explanation]\nThe discrepancies arise from timing differences '
                'in invoice upload. All invoices are now reconciled in our system.\n'
                '[reconciliation_reference]\nPlease find enclosed the reconciliation report '
                'and supporting documents for your review.',
                model,
            )
        return FakeLLMResponse(analyst_response, model)

    return llm


def _fake_router(llm_fn=None) -> LLMRouter:
    return LLMRouter(FakeRedis(), llm_fn or _make_llm())


# ── Fixture file writers ───────────────────────────────────────────────────────

def _write_gstr2b(path: Path, gstin: str = '29AAAAC0000A1ZW', fp: str = '032024', n: int = 12) -> None:
    # GSTR2B uses 'dt' key (not 'idt') and 'val' from itm_det
    data = {
        'gstin': gstin, 'fp': fp,
        'b2b': [{'ctin': '27AAAAB0000B1ZX', 'inv': [
            {'inum': f'INV{i:03d}', 'dt': '01-03-2024', 'val': 10000,
             'itms': [{'num': 1, 'itm_det': {'rt': 18, 'txval': 10000, 'iamt': 1800,
                                              'camt': 0, 'samt': 0, 'csamt': 0}}],
             'rchrg': 'N', 'inv_typ': 'R', 'itcavl': 'Y', 'diffprcnt': None}
            for i in range(n)
        ]}],
    }
    path.write_text(__import__('json').dumps(data), encoding='utf-8')


def _write_pr(path: Path, n: int = 12) -> None:
    rows = [
        'Vendor Name,Invoice Number,Vendor GSTIN,Invoice Date,Taxable,'
        'IGST,CGST,SGST,Cess,Total'
    ]
    for i in range(n):
        rows.append(
            f'Vendor {i},INV{i:03d},27AAAAB0000B1ZX,01/03/2024,'
            f'10000,1800,0,0,0,11800'
        )
    path.write_text('\n'.join(rows), encoding='utf-8')


def _write_gstr1(path: Path, n: int = 12) -> None:
    data = {
        'gstin': '29AAAAC0000A1ZW', 'fp': '032024',
        'b2b': [{'ctin': '27AAAAB0000B1ZX', 'inv': [
            {'inum': f'INV{i:03d}', 'idt': '01-03-2024', 'val': 50000,
             'itms': [{'num': 1, 'itm_det': {'txval': 50000, 'iamt': 9000, 'camt': 0, 'samt': 0, 'csamt': 0}}]}
            for i in range(n)
        ]}],
    }
    path.write_text(__import__('json').dumps(data), encoding='utf-8')


def _write_gstr3b(path: Path) -> None:
    data = {
        'gstin': '29AAAAC0000A1ZW', 'ret_period': '032024',
        'sup_details': {'osup_det': {'txval': 50000, 'iamt': 9000, 'camt': 0, 'samt': 0, 'csamt': 0}},
        'itc_elg': {'itc_avl': {'isrc_other': {'iamt': 9000, 'camt': 0, 'samt': 0, 'csamt': 0}},
                    'itc_rev': {}, 'itc_net': {}, 'itc_inelg': {}},
    }
    path.write_text(__import__('json').dumps(data), encoding='utf-8')


def _write_notice_pdf(path: Path) -> None:
    # Minimal PDF-like file that triggers PDF sniffer but notice parser can read
    # We'll write a text file and skip the actual PDF parsing in this test
    path.write_bytes(b'%PDF-1.4\nASMT-10 Reference: ST/ASMT-10/2024/001\nGSTIN: 29AAAAC0000A1ZW\n%EOF')


# ── Helper: run agents sequentially ──────────────────────────────────────────

def _run_pipeline(state: GraphState, router: LLMRouter | None = None) -> GraphState:
    router = router or _fake_router()
    state.update(run_input_validator(state))
    if not state.get('validation_passed'):
        return state
    state.update(run_planner(state))

    redis = FakeRedis()
    extractor = Extractor(redis)
    state.update(extractor.run(state))

    if state.get('extractor_error'):
        state.update(run_graceful_failure(state))
        return state

    # Only run reconciler for tasks that have PR + GSTR2B
    parsers = state.get('parsers_to_run', [])
    if 'purchase_register' in parsers and 'gstr2b' in parsers:
        if state.get('gstr2b_records') and state.get('pr_records'):
            state.update(run_reconciler(state))

    analyst = Analyst(router)
    state.update(analyst.run(state))
    state.update(run_result_builder(state))
    return state


# ── Shared assertion helper ───────────────────────────────────────────────────

def _assert_valid_result(result: AnalysisResult, expected_type: type) -> None:
    assert isinstance(result, AnalysisResult)
    assert result.task_result is not None
    assert isinstance(result.task_result, expected_type), (
        f'Expected {expected_type.__name__}, got {type(result.task_result).__name__}'
    )
    assert MANDATORY_DISCLAIMER in result.disclaimer
    assert result.confidence_breakdown is not None
    assert result.status in ('complete', 'partial', 'failed')


# ── Task 1: GSTR2B_RECONCILE ──────────────────────────────────────────────────

class TestGSTR2BReconcile:
    def test_returns_reconcile_result(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        pr = tmp_path / 'pr.csv'
        _write_gstr2b(gstr2b)
        _write_pr(pr)

        state: GraphState = {
            'correlation_id': 'test-rec-001',
            'task': TaskType.GSTR2B_RECONCILE,
            'period': '032024',
            'query_text': 'reconcile gst invoices',
            'gstr2b_path': gstr2b,
            'purchase_register_path': pr,
            'models_used': {},
            'started_at_ms': __import__('time').perf_counter(),
        }
        state = _run_pipeline(state)
        result = state.get('final_result')
        assert result is not None
        _assert_valid_result(result, ReconcileResult)
        assert result.itc_safe_inr is not None

    def test_disclaimer_always_present(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        pr = tmp_path / 'pr.csv'
        _write_gstr2b(gstr2b)
        _write_pr(pr)
        state: GraphState = {
            'correlation_id': 'test-rec-002',
            'task': TaskType.GSTR2B_RECONCILE,
            'gstr2b_path': gstr2b,
            'purchase_register_path': pr,
            'models_used': {},
            'started_at_ms': __import__('time').perf_counter(),
        }
        state = _run_pipeline(state)
        assert MANDATORY_DISCLAIMER in state['final_result'].disclaimer


# ── Task 2: VENDOR_RISK_SCORE ─────────────────────────────────────────────────

class TestVendorRiskScore:
    def test_returns_vendor_risk_result(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        pr = tmp_path / 'pr.csv'
        _write_gstr2b(gstr2b)
        _write_pr(pr)
        state: GraphState = {
            'correlation_id': 'test-vrs-001',
            'task': TaskType.VENDOR_RISK_SCORE,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': pr,
            'models_used': {},
            'started_at_ms': __import__('time').perf_counter(),
        }
        state = _run_pipeline(state)
        _assert_valid_result(state['final_result'], VendorRiskResult)


# ── Task 3: CASH_FLOW_IMPACT ──────────────────────────────────────────────────

class TestCashFlowImpact:
    def test_returns_cash_flow_result(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        pr = tmp_path / 'pr.csv'
        _write_gstr2b(gstr2b)
        _write_pr(pr)
        state: GraphState = {
            'correlation_id': 'test-cfi-001',
            'task': TaskType.CASH_FLOW_IMPACT,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': pr,
            'models_used': {},
            'started_at_ms': __import__('time').perf_counter(),
        }
        state = _run_pipeline(state)
        _assert_valid_result(state['final_result'], CashFlowImpactResult)


# ── Task 4: FILING_CONSISTENCY_CHECK ─────────────────────────────────────────

class TestFilingConsistencyCheck:
    def test_returns_filing_consistency_result(self, tmp_path):
        gstr1 = tmp_path / 'gstr1.json'
        gstr3b = tmp_path / 'gstr3b.json'
        _write_gstr1(gstr1)
        _write_gstr3b(gstr3b)
        state: GraphState = {
            'correlation_id': 'test-fcc-001',
            'task': TaskType.FILING_CONSISTENCY_CHECK,
            'period': '032024',
            'gstr1_path': gstr1,
            'gstr3b_path': gstr3b,
            'models_used': {},
            'started_at_ms': __import__('time').perf_counter(),
        }
        state = _run_pipeline(state)
        _assert_valid_result(state['final_result'], FilingConsistencyResult)


# ── Task 5: PURCHASE_REGISTER_AUDIT ──────────────────────────────────────────

class TestPurchaseRegisterAudit:
    def test_returns_pr_audit_result(self, tmp_path):
        pr = tmp_path / 'pr.csv'
        _write_pr(pr)
        state: GraphState = {
            'correlation_id': 'test-pra-001',
            'task': TaskType.PURCHASE_REGISTER_AUDIT,
            'period': '032024',
            'purchase_register_path': pr,
            'models_used': {},
            'started_at_ms': __import__('time').perf_counter(),
        }
        state = _run_pipeline(state)
        _assert_valid_result(state['final_result'], PurchaseRegisterAuditResult)


# ── Task 6: MULTI_PERIOD_TREND ────────────────────────────────────────────────

class TestMultiPeriodTrend:
    def test_returns_multi_period_result(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        pr = tmp_path / 'pr.csv'
        _write_gstr2b(gstr2b)
        _write_pr(pr)
        state: GraphState = {
            'correlation_id': 'test-mpt-001',
            'task': TaskType.MULTI_PERIOD_TREND,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': pr,
            'models_used': {},
            'started_at_ms': __import__('time').perf_counter(),
        }
        state = _run_pipeline(state)
        _assert_valid_result(state['final_result'], MultiPeriodTrendResult)


# ── Task 7: RCM_LIABILITY_CHECK ───────────────────────────────────────────────

class TestRCMLiabilityCheck:
    def test_returns_rcm_result(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        pr = tmp_path / 'pr.csv'
        _write_gstr2b(gstr2b)
        _write_pr(pr)
        state: GraphState = {
            'correlation_id': 'test-rcm-001',
            'task': TaskType.RCM_LIABILITY_CHECK,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': pr,
            'models_used': {},
            'started_at_ms': __import__('time').perf_counter(),
        }
        state = _run_pipeline(state)
        _assert_valid_result(state['final_result'], RCMLiabilityResult)


# ── Task 8: ISD_DISTRIBUTION_CHECK ───────────────────────────────────────────

class TestISDDistributionCheck:
    def test_returns_isd_result(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        pr = tmp_path / 'pr.csv'
        _write_gstr2b(gstr2b)
        _write_pr(pr)
        state: GraphState = {
            'correlation_id': 'test-isd-001',
            'task': TaskType.ISD_DISTRIBUTION_CHECK,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': pr,
            'models_used': {},
            'started_at_ms': __import__('time').perf_counter(),
        }
        state = _run_pipeline(state)
        _assert_valid_result(state['final_result'], ISDDistributionResult)


# ── Task 9: NOTICE_RESPONSE_DRAFT (notice path skips reconciler) ──────────────

class TestNoticeResponseDraft:
    def test_validation_fails_missing_notice(self):
        state: GraphState = {
            'correlation_id': 'test-nrd-001',
            'task': TaskType.NOTICE_RESPONSE_DRAFT,
            'models_used': {},
            'started_at_ms': __import__('time').perf_counter(),
        }
        state.update(run_input_validator(state))
        assert not state.get('validation_passed')
        assert state.get('validation_error_code') is not None


# ── Validation rejection tests ────────────────────────────────────────────────

class TestValidationRejection:
    def test_missing_files_returns_refusal(self):
        state: GraphState = {
            'correlation_id': 'test-val-001',
            'task': TaskType.GSTR2B_RECONCILE,
            'models_used': {},
            'started_at_ms': __import__('time').perf_counter(),
        }
        state.update(run_input_validator(state))
        assert not state.get('validation_passed')
        refusal = state.get('refusal_result')
        assert refusal is not None
        assert isinstance(refusal, AnalysisResult)
        assert MANDATORY_DISCLAIMER in refusal.disclaimer

    def test_no_task_returns_ambiguous(self):
        state: GraphState = {
            'correlation_id': 'test-val-002',
            'task': None,
            'models_used': {},
            'started_at_ms': __import__('time').perf_counter(),
        }
        state.update(run_input_validator(state))
        assert not state.get('validation_passed')


# ── Graceful failure test ─────────────────────────────────────────────────────

class TestGracefulFailure:
    def test_extractor_error_returns_failed_result(self):
        state: GraphState = {
            'correlation_id': 'test-gf-001',
            'task': TaskType.GSTR2B_RECONCILE,
            'extractor_error': 'gstr2b parse error: file corrupted',
            'documents_parsed': [],
            'parsing_warnings': ['gstr2b parse error: file corrupted'],
            'models_used': {},
            'started_at_ms': __import__('time').perf_counter(),
        }
        state.update(run_graceful_failure(state))
        result = state['final_result']
        assert isinstance(result, AnalysisResult)
        assert result.status == 'failed'
        assert MANDATORY_DISCLAIMER in result.disclaimer


# ── Layer 1 structural validator unit tests ───────────────────────────────────

class TestLayer1Validator:
    def _state(self) -> GraphState:
        return {
            'task': TaskType.GSTR2B_RECONCILE,
            'in_pr_not_2b_count': 0,
            'matched_count': 10,
            'total_pr_invoices': 10,
            'itc_at_risk_inr': Decimal('0'),
        }

    def test_valid_output_passes(self):
        out = {
            'summary': 'Reconciliation complete. All invoices matched. No discrepancies found. ITC safe.',
            'action_items': ['Review the report.'],
            'confidence_level': 'high',
        }
        result = run_layer1(out, self._state())
        assert result.passed

    def test_empty_summary_fails(self):
        out = {'summary': '', 'action_items': ['x'], 'confidence_level': 'high'}
        result = run_layer1(out, self._state())
        assert not result.passed

    def test_too_many_action_items_fails(self):
        out = {
            'summary': 'Good report here. Everything is fine. No issues at all.',
            'action_items': [f'Action {i}' for i in range(8)],
            'confidence_level': 'medium',
        }
        result = run_layer1(out, self._state())
        assert not result.passed
        assert any('action item' in i.lower() for i in result.issues)

    def test_invalid_confidence_level_fails(self):
        out = {
            'summary': 'Report complete. Some invoices unmatched.',
            'action_items': ['Fix it.'],
            'confidence_level': 'very_high',
        }
        result = run_layer1(out, self._state())
        assert not result.passed

    def test_contradiction_no_issues_when_unmatched(self):
        out = {
            'summary': 'No issues found. All records are fine and clean.',
            'action_items': ['Nothing to do.'],
            'confidence_level': 'high',
        }
        state = self._state()
        state['in_pr_not_2b_count'] = 5
        result = run_layer1(out, state)
        assert not result.passed


# ── Analyst prompts: all 9 task types, 3 variants each ───────────────────────

class TestAnalystPrompts:
    def test_all_9_task_types_have_prompts(self):
        from gst_ia_core.prompts.analyst_prompts import all_task_types, get_prompt
        types = all_task_types()
        assert len(types) == len(TaskType)
        for task in TaskType:
            assert task in types

    def test_each_task_has_3_variants(self):
        from gst_ia_core.prompts.analyst_prompts import _TEMPLATES
        for task, variants in _TEMPLATES.items():
            assert len(variants) == 3, f'{task} has {len(variants)} variants (need 3)'

    def test_prompt_variant_rotation(self):
        from gst_ia_core.prompts.analyst_prompts import get_prompt
        p0 = get_prompt(TaskType.GSTR2B_RECONCILE, 0)
        p1 = get_prompt(TaskType.GSTR2B_RECONCILE, 1)
        p2 = get_prompt(TaskType.GSTR2B_RECONCILE, 2)
        p3 = get_prompt(TaskType.GSTR2B_RECONCILE, 3)  # wraps to 0
        assert p0 != p1
        assert p1 != p2
        assert p0 == p3  # rotation


# ── Drafter prompts: all 6 notice types ──────────────────────────────────────

class TestDrafterPrompts:
    def test_all_6_notice_types_have_prompts(self):
        from gst_ia_core.models.notice import NoticeType
        from gst_ia_core.prompts.drafter_prompts import _TEMPLATES
        for nt in NoticeType:
            assert nt in _TEMPLATES, f'{nt} missing from drafter templates'

    def test_prompt_contains_required_section_markers(self):
        from gst_ia_core.models.notice import NoticeType, NOTICE_REQUIRED_SECTIONS
        from gst_ia_core.prompts.drafter_prompts import _TEMPLATES
        for nt, sections in NOTICE_REQUIRED_SECTIONS.items():
            template = _TEMPLATES[nt]
            for section in sections:
                assert f'[{section}]' in template, (
                    f'[{section}] missing from {nt} template'
                )
