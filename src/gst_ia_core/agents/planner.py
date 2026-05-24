from __future__ import annotations

from gst_ia_core.models.request import TaskType
from gst_ia_core.state import GraphState

# Maps each task type to the parser names that must run
_TASK_PARSERS: dict[TaskType, list[str]] = {
    TaskType.GSTR2B_RECONCILE:         ['gstr2b', 'purchase_register'],
    TaskType.VENDOR_RISK_SCORE:        ['gstr2b', 'purchase_register'],
    TaskType.CASH_FLOW_IMPACT:         ['gstr2b', 'purchase_register'],
    TaskType.NOTICE_RESPONSE_DRAFT:    ['notice_pdf'],
    TaskType.FILING_CONSISTENCY_CHECK: ['gstr1', 'gstr3b'],
    TaskType.PURCHASE_REGISTER_AUDIT:  ['purchase_register'],
    TaskType.MULTI_PERIOD_TREND:       ['gstr2b', 'purchase_register'],
    TaskType.RCM_LIABILITY_CHECK:      ['gstr2b', 'purchase_register'],
    TaskType.ISD_DISTRIBUTION_CHECK:   ['gstr2b', 'purchase_register'],
}


def run_planner(state: GraphState) -> dict:
    """Node 2: decide which parsers the Extractor should run."""
    task = state['task']
    parsers = _TASK_PARSERS.get(task, [])
    return {'parsers_to_run': parsers}
