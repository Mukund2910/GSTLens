"""Integration tests for LangGraph graph wiring (Phase 11).

Uses real fixture files and fake LLM/Redis — no real network calls.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Optional

import pytest

from gst_ia_core.agents.analyst import Analyst
from gst_ia_core.agents.drafter import Drafter
from gst_ia_core.agents.extractor import Extractor
from gst_ia_core.graph import build_graph
from gst_ia_core.llm_router import LLMRouter
from gst_ia_core.models.request import AnalysisRequest, TaskType
from gst_ia_core.models.response import AnalysisResult
from gst_ia_core.models.task_results import ReconcileResult
from gst_ia_core.state import GraphState

# ── Fixtures ─────────────────────────────────────────────────────────────────

FIXTURES = Path(__file__).parent.parent / 'fixtures'
CSV_PR = FIXTURES / 'purchase_registers' / 'csv_generic.csv'


def _write_gstr2b(path: Path, n: int = 10) -> Path:
    """Write a minimal GSTR2B JSON with n B2B invoices (validator requires ≥10)."""
    invoices = [
        {
            'inum': f'INV/2024/{i:04d}',
            'dt': '01-03-2024',
            'val': 118000,
            'pos': '29',
            'rev': 'N',
            'itms': [{'num': 1, 'itm_det': {'rt': 18, 'txval': 100000, 'igst': 18000, 'cgst': 0, 'sgst': 0, 'cess': 0}}],
            'itcavl': 'Y',
            'elgblitc': 18000,
            'diffprcnt': None,
            'rchrg': 'N',
        }
        for i in range(n)
    ]
    data = {
        'gstin': '29AAAAC0000A1ZW',
        'ret_period': '032024',
        'b2b': [{'ctin': '27BBBBB1234C1Z5', 'trdnm': 'Test Vendor Pvt Ltd', 'inv': invoices}],
    }
    path.write_text(json.dumps(data))
    return path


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


def _make_llm():
    """Fake LLM that returns canned JSON for analyst and layer-3 reviewer calls."""
    analyst_json = json.dumps({
        'summary': 'Reconciliation completed. Invoices analysed for the period.',
        'action_items': ['Review unmatched invoices', 'Chase vendor for corrections'],
        'confidence_level': 'high',
    })
    reviewer_json = json.dumps({
        'review_passed': True,
        'reviewer_notes': 'Output is factually consistent with source data.',
    })

    def _llm(*, model: str, messages: list[dict], temperature: float = 0.1, **kwargs: Any) -> FakeLLMResponse:
        if temperature == 0.7:   # Layer 3 independent reviewer
            return FakeLLMResponse(reviewer_json, model)
        return FakeLLMResponse(analyst_json, model)

    return _llm


def _build_infra(redis=None):
    """Build test infrastructure: fake Redis, fake LLM, router, extractor, drafter, analyst."""
    r = redis or FakeRedis()
    llm = _make_llm()
    router = LLMRouter(redis_client=r, llm_callable=llm)
    extractor = Extractor(redis_client=r)
    drafter = Drafter(router=router)
    analyst = Analyst(router=router)
    return r, router, extractor, drafter, analyst


class BrokenExtractor(Extractor):
    """Extractor that always reports a critical parse error."""

    def run(self, state: GraphState) -> dict:
        return {
            'extractor_error': 'injected test error: parser exploded',
            'parsing_warnings': ['injected test error: parser exploded'],
            'documents_parsed': [],
            'raw_row_keys': {},
        }


# ── Tests ─────────────────────────────────────────────────────────────────────

class TestGraphCompiles:
    def test_build_graph_returns_compiled_graph(self):
        _, _, extractor, drafter, analyst = _build_infra()
        graph = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)
        assert graph is not None

    def test_graph_has_all_expected_nodes(self):
        _, _, extractor, drafter, analyst = _build_infra()
        graph = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)
        # LangGraph compiled graph exposes nodes directly on .nodes
        node_names = set(graph.nodes.keys())
        expected = {
            'input_validator', 'planner', 'extractor',
            'reconciler', 'drafter', 'analyst',
            'result_builder', 'graceful_failure',
        }
        assert expected.issubset(node_names)

    def test_build_graph_can_be_compiled_twice_independently(self):
        _, _, extractor, drafter, analyst = _build_infra()
        g1 = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)
        g2 = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)
        assert g1 is not g2  # separate compiled instances


class TestValidationFailurePath:
    def test_missing_task_returns_refusal(self):
        _, _, extractor, drafter, analyst = _build_infra()
        graph = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)

        # State with no task → InputValidator returns TASK_AMBIGUOUS refusal
        state: GraphState = {   # type: ignore[assignment]
            'correlation_id': 'graph-test-no-task',
            'period': '032024',
        }
        output = graph.invoke(state)
        result: AnalysisResult = output['final_result']

        assert result.status == 'failed'
        assert result.requires_ca_review is True
        assert 'rejected' in result.summary.lower() or 'ambiguous' in result.summary.lower()

    def test_missing_required_file_returns_refusal(self):
        _, _, extractor, drafter, analyst = _build_infra()
        graph = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)

        # GSTR2B_RECONCILE with no gstr2b_path → MISSING_REQUIRED_INPUT
        state: GraphState = {   # type: ignore[assignment]
            'correlation_id': 'graph-test-missing-file',
            'task': TaskType.GSTR2B_RECONCILE,
            'period': '032024',
            # gstr2b_path intentionally omitted
        }
        output = graph.invoke(state)
        result: AnalysisResult = output['final_result']

        assert result.status == 'failed'
        assert result.requires_ca_review is True

    def test_refusal_contains_mandatory_disclaimer(self):
        from gst_ia_core.models.response import MANDATORY_DISCLAIMER
        _, _, extractor, drafter, analyst = _build_infra()
        graph = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)

        state: GraphState = {   # type: ignore[assignment]
            'correlation_id': 'graph-test-disclaimer',
            'period': '032024',
        }
        output = graph.invoke(state)
        result: AnalysisResult = output['final_result']

        assert result.disclaimer == MANDATORY_DISCLAIMER


class TestExtractorErrorPath:
    def test_extractor_error_produces_failed_status(self, tmp_path):
        r = FakeRedis()
        llm = _make_llm()
        router = LLMRouter(redis_client=r, llm_callable=llm)
        broken = BrokenExtractor(redis_client=r)
        drafter = Drafter(router=router)
        analyst = Analyst(router=router)

        graph = build_graph(extractor=broken, drafter=drafter, analyst=analyst)

        gstr2b = _write_gstr2b(tmp_path / 'gstr2b.json', n=10)
        state: GraphState = {   # type: ignore[assignment]
            'correlation_id': 'graph-test-extractor-err',
            'task': TaskType.GSTR2B_RECONCILE,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': CSV_PR,
            'started_at_ms': time.perf_counter(),
        }
        output = graph.invoke(state)
        result: AnalysisResult = output['final_result']

        assert result.status == 'failed'
        assert result.requires_ca_review is True

    def test_extractor_error_message_in_warnings(self, tmp_path):
        r = FakeRedis()
        llm = _make_llm()
        router = LLMRouter(redis_client=r, llm_callable=llm)
        broken = BrokenExtractor(redis_client=r)
        drafter = Drafter(router=router)
        analyst = Analyst(router=router)

        graph = build_graph(extractor=broken, drafter=drafter, analyst=analyst)

        gstr2b = _write_gstr2b(tmp_path / 'gstr2b.json', n=10)
        state: GraphState = {   # type: ignore[assignment]
            'correlation_id': 'graph-test-extractor-err2',
            'task': TaskType.GSTR2B_RECONCILE,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': CSV_PR,
            'started_at_ms': time.perf_counter(),
        }
        output = graph.invoke(state)
        result: AnalysisResult = output['final_result']

        assert any('injected test error' in w for w in result.warnings)


class TestGSTR2BReconcileEndToEnd:
    """End-to-end tests using real parsers + real fixture files + fake LLM."""

    def test_happy_path_returns_analysis_result(self, tmp_path):
        _, _, extractor, drafter, analyst = _build_infra()
        graph = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)

        gstr2b = _write_gstr2b(tmp_path / 'gstr2b.json', n=10)
        state: GraphState = {   # type: ignore[assignment]
            'correlation_id': 'graph-test-e2e-001',
            'task': TaskType.GSTR2B_RECONCILE,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': CSV_PR,
            'started_at_ms': time.perf_counter(),
        }
        output = graph.invoke(state)

        assert 'final_result' in output
        result: AnalysisResult = output['final_result']
        assert isinstance(result, AnalysisResult)

    def test_happy_path_returns_reconcile_task_result(self, tmp_path):
        _, _, extractor, drafter, analyst = _build_infra()
        graph = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)

        gstr2b = _write_gstr2b(tmp_path / 'gstr2b.json', n=10)
        state: GraphState = {   # type: ignore[assignment]
            'correlation_id': 'graph-test-e2e-002',
            'task': TaskType.GSTR2B_RECONCILE,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': CSV_PR,
            'started_at_ms': time.perf_counter(),
        }
        output = graph.invoke(state)
        result: AnalysisResult = output['final_result']

        assert isinstance(result.task_result, ReconcileResult)

    def test_happy_path_status_is_complete(self, tmp_path):
        _, _, extractor, drafter, analyst = _build_infra()
        graph = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)

        gstr2b = _write_gstr2b(tmp_path / 'gstr2b.json', n=10)
        state: GraphState = {   # type: ignore[assignment]
            'correlation_id': 'graph-test-e2e-003',
            'task': TaskType.GSTR2B_RECONCILE,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': CSV_PR,
            'started_at_ms': time.perf_counter(),
        }
        output = graph.invoke(state)
        result: AnalysisResult = output['final_result']

        assert result.status == 'complete'

    def test_happy_path_disclaimer_always_present(self, tmp_path):
        from gst_ia_core.models.response import MANDATORY_DISCLAIMER
        _, _, extractor, drafter, analyst = _build_infra()
        graph = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)

        gstr2b = _write_gstr2b(tmp_path / 'gstr2b.json', n=10)
        state: GraphState = {   # type: ignore[assignment]
            'correlation_id': 'graph-test-e2e-004',
            'task': TaskType.GSTR2B_RECONCILE,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': CSV_PR,
            'started_at_ms': time.perf_counter(),
        }
        output = graph.invoke(state)
        result: AnalysisResult = output['final_result']

        assert result.disclaimer == MANDATORY_DISCLAIMER

    def test_happy_path_has_llm_summary(self, tmp_path):
        _, _, extractor, drafter, analyst = _build_infra()
        graph = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)

        gstr2b = _write_gstr2b(tmp_path / 'gstr2b.json', n=10)
        state: GraphState = {   # type: ignore[assignment]
            'correlation_id': 'graph-test-e2e-005',
            'task': TaskType.GSTR2B_RECONCILE,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': CSV_PR,
            'started_at_ms': time.perf_counter(),
        }
        output = graph.invoke(state)
        result: AnalysisResult = output['final_result']

        assert result.summary  # non-empty string from fake LLM

    def test_happy_path_correlation_id_propagated(self, tmp_path):
        _, _, extractor, drafter, analyst = _build_infra()
        graph = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)

        cid = 'graph-test-correlation-42'
        gstr2b = _write_gstr2b(tmp_path / 'gstr2b.json', n=10)
        state: GraphState = {   # type: ignore[assignment]
            'correlation_id': cid,
            'task': TaskType.GSTR2B_RECONCILE,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': CSV_PR,
            'started_at_ms': time.perf_counter(),
        }
        output = graph.invoke(state)
        result: AnalysisResult = output['final_result']

        assert result.correlation_id == cid

    def test_happy_path_confidence_level_set(self, tmp_path):
        from gst_ia_core.models.response import Confidence
        _, _, extractor, drafter, analyst = _build_infra()
        graph = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)

        gstr2b = _write_gstr2b(tmp_path / 'gstr2b.json', n=10)
        state: GraphState = {   # type: ignore[assignment]
            'correlation_id': 'graph-test-e2e-006',
            'task': TaskType.GSTR2B_RECONCILE,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': CSV_PR,
            'started_at_ms': time.perf_counter(),
        }
        output = graph.invoke(state)
        result: AnalysisResult = output['final_result']

        assert result.confidence_level in (Confidence.HIGH, Confidence.MEDIUM, Confidence.LOW)

    def test_happy_path_task_result_has_invoice_counts(self, tmp_path):
        _, _, extractor, drafter, analyst = _build_infra()
        graph = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)

        gstr2b = _write_gstr2b(tmp_path / 'gstr2b.json', n=10)
        state: GraphState = {   # type: ignore[assignment]
            'correlation_id': 'graph-test-e2e-007',
            'task': TaskType.GSTR2B_RECONCILE,
            'period': '032024',
            'gstr2b_path': gstr2b,
            'purchase_register_path': CSV_PR,
            'started_at_ms': time.perf_counter(),
        }
        output = graph.invoke(state)
        result: AnalysisResult = output['final_result']
        task_result: ReconcileResult = result.task_result

        assert task_result.total_pr_invoices > 0
        assert task_result.total_2b_invoices > 0
