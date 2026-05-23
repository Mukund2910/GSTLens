"""GST-IA Core — automated Indian GST compliance library."""

from gst_ia_core.models.request import AnalysisRequest
from gst_ia_core.models.response import AnalysisResult

__version__ = '0.1.0'
__all__ = ['AnalysisRequest', 'AnalysisResult', 'run_analysis']


def run_analysis(request: AnalysisRequest) -> AnalysisResult:
    """Entry point for the GST-IA pipeline. Implemented in Phase 11 (graph wiring)."""
    from gst_ia_core.runner import run_analysis as _run
    return _run(request)
