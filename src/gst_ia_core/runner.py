from __future__ import annotations

import os
import time
import uuid
from typing import Any, Optional

from gst_ia_core.agents.analyst import Analyst
from gst_ia_core.agents.drafter import Drafter
from gst_ia_core.agents.extractor import Extractor
from gst_ia_core.graph import build_graph
from gst_ia_core.llm_router import LLMRouter, RateLimitError  # noqa: F401
from gst_ia_core.models.request import AnalysisRequest
from gst_ia_core.models.response import AnalysisResult
from gst_ia_core.state import GraphState

_graph = None  # compiled once on first call to run_analysis()


def _make_redis():
    import redis  # type: ignore[import]
    url = os.environ.get('REDIS_URL', 'redis://localhost:6379/0')
    return redis.from_url(url, decode_responses=False)


def _make_llm_callable():
    """Return a callable wrapping Google Gemini via langchain-google-genai."""
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI  # type: ignore[import]
    except ImportError as exc:
        raise RuntimeError(
            'langchain-google-genai not installed. '
            'Run: pip install langchain-google-genai  and set GOOGLE_API_KEY.'
        ) from exc

    def _call(*, model: str, messages: list[dict], **kwargs: Any) -> Any:
        client = ChatGoogleGenerativeAI(model=model)
        return client.invoke(messages, **kwargs)

    return _call


def _get_graph():
    global _graph
    if _graph is None:
        redis_client = _make_redis()
        llm_fn = _make_llm_callable()
        router = LLMRouter(redis_client=redis_client, llm_callable=llm_fn)
        extractor = Extractor(redis_client=redis_client)
        drafter = Drafter(router=router)
        analyst = Analyst(router=router)
        _graph = build_graph(extractor=extractor, drafter=drafter, analyst=analyst)
    return _graph


def _request_to_state(request: AnalysisRequest) -> GraphState:
    return GraphState(
        correlation_id=request.correlation_id or str(uuid.uuid4()),
        task=request.task,
        period=request.period,
        gstr2b_path=request.gstr2b_path,
        purchase_register_path=request.purchase_register_path,
        gstr1_path=request.gstr1_path,
        gstr3b_path=request.gstr3b_path,
        notice_path=request.notice_path,
        started_at_ms=time.perf_counter(),
    )


def run_analysis(request: AnalysisRequest) -> AnalysisResult:
    """Run the full LangGraph analysis pipeline and return a typed result."""
    graph = _get_graph()
    state = _request_to_state(request)
    output = graph.invoke(state)
    result: Optional[AnalysisResult] = output.get('final_result')
    if result is None:
        raise RuntimeError('Graph returned no final_result — pipeline may have a missing edge')
    return result
