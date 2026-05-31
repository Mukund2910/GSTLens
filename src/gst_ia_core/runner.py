from __future__ import annotations

import os
import time
import uuid
from typing import Any, Optional

from gst_ia_core.agents.analyst import Analyst
from gst_ia_core.agents.drafter import Drafter
from gst_ia_core.agents.extractor import Extractor
from gst_ia_core.agents.itc_advisor import ITCAdvisor
from gst_ia_core.agents.mismatch_explainer import MismatchExplainer
from gst_ia_core.agents.result_builder import ResultBuilderNode
from gst_ia_core.agents.vendor_communicator import VendorCommunicator
from gst_ia_core.graph import build_graph
from gst_ia_core.llm_router import LLMRouter, RateLimitError  # noqa: F401
from gst_ia_core.models.request import AnalysisRequest
from gst_ia_core.models.response import AnalysisResult
from gst_ia_core.state import GraphState

_graph = None  # compiled once on first call to run_analysis()


def _make_redis():
    import redis  # type: ignore[import]
    from gst_ia_core.config import GSTIASettings
    url = GSTIASettings().redis_url
    return redis.from_url(url, decode_responses=False)


def _make_llm_callable():
    """Return a callable wrapping Google Gemini via langchain-google-genai."""
    from gst_ia_core.config import GSTIASettings
    api_key = GSTIASettings().google_api_key

    # Fail loudly on a missing key. If we passed google_api_key=None to
    # ChatGoogleGenerativeAI it would silently fall back to Application Default
    # Credentials (e.g. the Firebase service account), which then 403s against
    # whatever GCP project owns those credentials — a confusing failure that
    # looks like the wrong key is being used. Refuse to start instead.
    if not api_key:
        raise RuntimeError(
            'No Gemini API key configured. Set GSTIA_GOOGLE_API_KEY in .env '
            '(see .env.example). Without it the Gemini client would fall back '
            'to Application Default Credentials and call the wrong GCP project.'
        )

    try:
        from langchain_google_genai import ChatGoogleGenerativeAI  # type: ignore[import]
    except ImportError as exc:
        raise RuntimeError(
            'langchain-google-genai not installed. '
            'Run: pip install langchain-google-genai'
        ) from exc

    def _call(*, model: str, messages: list[dict], **kwargs: Any) -> Any:
        client = ChatGoogleGenerativeAI(model=model, google_api_key=api_key)
        try:
            return client.invoke(messages, **kwargs)
        except Exception as exc:
            msg = str(exc)
            msg_lower = msg.lower()
            if '429' in msg or 'resource_exhausted' in msg_lower or 'quota' in msg_lower or 'rate' in msg_lower:
                raise RateLimitError(msg, retry_after=_parse_retry_after(msg)) from exc
            raise

    return _call


def _parse_retry_after(error_msg: str) -> int:
    """Derive cooldown seconds from a Gemini 429 error message.

    - Daily quota exhausted → 86400 s (24 h) so we skip this model all day.
    - Per-minute throttle  → retryDelay from the error + a small buffer.
    - Unknown              → 90 s safe default.
    """
    import re as _re
    is_daily = 'PerDay' in error_msg or 'per_day' in error_msg.lower()
    if is_daily:
        return 86400  # don't touch this model again today

    # Extract retryDelay from error JSON, e.g. "retryDelay": "36.1s"
    m = _re.search(r'"retryDelay"\s*:\s*"([\d.]+)s"', error_msg)
    if m:
        return max(int(float(m.group(1))) + 5, 30)  # add 5s buffer, min 30s

    return 90  # safe default for unknown throttle type


def _get_graph():
    global _graph
    if _graph is None:
        redis_client = _make_redis()
        llm_fn = _make_llm_callable()
        router = LLMRouter(redis_client=redis_client, llm_callable=llm_fn)
        extractor = Extractor(redis_client=redis_client)
        drafter   = Drafter(router=router)
        # Sub-services that Analyst and ResultBuilderNode use for LLM-backed
        # enrichment. Constructed once per process; the LLMRouter handles
        # caching, rate-limit budgeting, and model fallback inside each call.
        mismatch_explainer  = MismatchExplainer(router=router)
        itc_advisor         = ITCAdvisor(router=router)
        vendor_communicator = VendorCommunicator(router=router)
        analyst = Analyst(
            router=router,
            mismatch_explainer=mismatch_explainer,
            itc_advisor=itc_advisor,
        )
        result_builder_node = ResultBuilderNode(communicator=vendor_communicator)
        _graph = build_graph(
            extractor=extractor,
            drafter=drafter,
            analyst=analyst,
            result_builder_node=result_builder_node,
        )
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
