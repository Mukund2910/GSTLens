"""Regression tests for `runner._get_graph()` agent-wiring.

These guard the fix where `Analyst` and `ResultBuilderNode` must be constructed
with their LLM-backed sub-services (`MismatchExplainer`, `ITCAdvisor`,
`VendorCommunicator`). The previous bug was that runner.py constructed
`Analyst(router=router)` only, leaving those enrichment paths dead, and
build_graph fell back to the bare `run_result_builder` so VendorCommunicator
was never reachable. Both of those would still pass every other test in the
suite (it mocks above this layer), so without these guards the wiring could
silently regress.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from gst_ia_core.agents.analyst import Analyst
from gst_ia_core.agents.itc_advisor import ITCAdvisor
from gst_ia_core.agents.mismatch_explainer import MismatchExplainer
from gst_ia_core.agents.result_builder import ResultBuilderNode
from gst_ia_core.agents.vendor_communicator import VendorCommunicator


@pytest.fixture
def patched_runner(monkeypatch):
    """Patch the external deps so `_get_graph()` can run in isolation."""
    import gst_ia_core.runner as runner

    monkeypatch.setattr(runner, '_make_redis', lambda: MagicMock(name='redis'))
    monkeypatch.setattr(runner, '_make_llm_callable', lambda: (lambda **kw: None))
    # Force a fresh compilation so the cached graph from a prior test doesn't hide bugs.
    runner._graph = None
    yield runner
    runner._graph = None


@pytest.fixture
def captured(patched_runner, monkeypatch):
    """Capture the kwargs passed to Analyst, ResultBuilderNode, and build_graph."""
    cap: dict = {'analyst': None, 'result_builder_node': None, 'build_graph': None}

    real_analyst_init = Analyst.__init__
    real_rb_init      = ResultBuilderNode.__init__

    def analyst_init(self, *args, **kwargs):
        cap['analyst'] = (args, dict(kwargs))
        real_analyst_init(self, *args, **kwargs)

    def rb_init(self, *args, **kwargs):
        cap['result_builder_node'] = (args, dict(kwargs))
        real_rb_init(self, *args, **kwargs)

    import gst_ia_core.graph as graph_mod
    real_build_graph = graph_mod.build_graph

    def fake_build_graph(**kwargs):
        cap['build_graph'] = dict(kwargs)
        return real_build_graph(**kwargs)

    monkeypatch.setattr(Analyst, '__init__', analyst_init)
    monkeypatch.setattr(ResultBuilderNode, '__init__', rb_init)
    # Patch the symbol the runner imports, not the source module.
    monkeypatch.setattr('gst_ia_core.runner.build_graph', fake_build_graph)

    patched_runner._get_graph()
    return cap


def test_analyst_is_constructed_with_mismatch_explainer(captured):
    _args, kwargs = captured['analyst']
    assert isinstance(kwargs.get('mismatch_explainer'), MismatchExplainer), (
        'Analyst was constructed without a MismatchExplainer — the IN_PR_NOT_2B '
        'enrichment path is dead.'
    )


def test_analyst_is_constructed_with_itc_advisor(captured):
    _args, kwargs = captured['analyst']
    assert isinstance(kwargs.get('itc_advisor'), ITCAdvisor), (
        'Analyst was constructed without an ITCAdvisor — ITC_BLOCKED/PARTIAL_ITC '
        'enrichment is dead.'
    )


def test_result_builder_node_is_constructed_with_vendor_communicator(captured):
    _args, kwargs = captured['result_builder_node']
    assert isinstance(kwargs.get('communicator'), VendorCommunicator), (
        'ResultBuilderNode was constructed without a VendorCommunicator — '
        'vendor chase messages never get generated.'
    )


def test_build_graph_receives_result_builder_node_not_fallback(captured):
    """build_graph must be invoked with a real ResultBuilderNode, not the
    fallback `run_result_builder` function."""
    kwargs = captured['build_graph']
    assert kwargs is not None, 'build_graph was never called'
    rbn = kwargs.get('result_builder_node')
    assert isinstance(rbn, ResultBuilderNode), (
        f'build_graph was called with result_builder_node={type(rbn).__name__} — '
        f'the result_builder node is back to the fallback path.'
    )


def test_vendor_communicator_reachable_through_result_builder_node(captured):
    """The VendorCommunicator that ResultBuilderNode owns must be the SAME
    instance as the one passed to build_graph (no shadow copy)."""
    rbn_kwargs = captured['result_builder_node'][1]
    rbn = captured['build_graph']['result_builder_node']
    assert rbn._communicator is rbn_kwargs['communicator'], (
        'ResultBuilderNode stored a different VendorCommunicator instance than '
        'the one it was constructed with.'
    )


def test_graph_compiles_after_wiring(patched_runner):
    """If any of the wired agents are broken at construction time, the compiled
    graph still must exist (compilation only fails on graph-shape errors, not
    node-runtime errors, but this catches that level of regression)."""
    graph = patched_runner._get_graph()
    assert graph is not None
