from __future__ import annotations

from typing import Optional, Union

from langgraph.graph import END, START, StateGraph

from gst_ia_core.agents.analyst import Analyst
from gst_ia_core.agents.drafter import Drafter
from gst_ia_core.agents.extractor import Extractor
from gst_ia_core.agents.graceful_failure import run_graceful_failure
from gst_ia_core.agents.input_validator_node import run_input_validator
from gst_ia_core.agents.planner import run_planner
from gst_ia_core.agents.reconciler import run_reconciler
from gst_ia_core.agents.result_builder import ResultBuilderNode, run_result_builder
from gst_ia_core.models.request import TaskType
from gst_ia_core.state import GraphState


def _route_after_validation(state: GraphState) -> str:
    return 'planner' if state.get('validation_passed') else 'result_builder'


def _route_after_extractor(state: GraphState) -> str:
    if state.get('extractor_error'):
        return 'graceful_failure'
    if state.get('task') == TaskType.NOTICE_RESPONSE_DRAFT:
        return 'drafter'
    return 'reconciler'


def build_graph(
    extractor: Extractor,
    drafter: Drafter,
    analyst: Analyst,
    result_builder_node: Optional[ResultBuilderNode] = None,
):
    """Build and compile the LangGraph analysis pipeline.

    Compiled once; pass the result to run_analysis() for all requests.
    Pipeline: START → InputValidator → Planner → Extractor
              → {Reconciler | Drafter} → Analyst → BuildResult → END
    Short-circuit: validation fails → BuildResult(refusal); extractor error → GracefulFailure → END
    """
    builder: StateGraph = StateGraph(GraphState)

    result_builder_fn = result_builder_node.run if result_builder_node else run_result_builder

    builder.add_node('input_validator', run_input_validator)
    builder.add_node('planner', run_planner)
    builder.add_node('extractor', extractor.run)
    builder.add_node('reconciler', run_reconciler)
    builder.add_node('drafter', drafter.run)
    builder.add_node('analyst', analyst.run)
    builder.add_node('result_builder', result_builder_fn)
    builder.add_node('graceful_failure', run_graceful_failure)

    builder.add_edge(START, 'input_validator')
    builder.add_conditional_edges('input_validator', _route_after_validation)
    builder.add_edge('planner', 'extractor')
    builder.add_conditional_edges('extractor', _route_after_extractor)
    builder.add_edge('reconciler', 'analyst')
    builder.add_edge('drafter', 'analyst')
    builder.add_edge('analyst', 'result_builder')
    builder.add_edge('result_builder', END)
    builder.add_edge('graceful_failure', END)

    return builder.compile()
