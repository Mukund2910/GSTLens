from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Optional, TypedDict

from gst_ia_core.models.enrichment import ITCBlockSummaryItem
from gst_ia_core.models.invoice import MatchResult
from gst_ia_core.models.notice import NoticeRecord
from gst_ia_core.models.request import TaskType
from gst_ia_core.models.response import AnalysisResult, Confidence, ConfidenceBreakdown
from gst_ia_core.models.vendor import VendorSummary
from gst_ia_core.validation.input_validator import ValidatorInput


class GraphState(TypedDict, total=False):
    # ── Request identity ──────────────────────────────────────────────────────
    correlation_id: str
    tenant_id: str
    client_id: str
    task: TaskType
    period: Optional[str]
    query_text: str

    # ── File paths (set by API layer before graph entry) ──────────────────────
    gstr2b_path: Optional[Path]
    purchase_register_path: Optional[Path]
    gstr1_path: Optional[Path]
    gstr3b_path: Optional[Path]
    notice_path: Optional[Path]

    # ── After InputValidator node ─────────────────────────────────────────────
    validation_passed: bool
    validation_error_code: Optional[str]
    validation_error_message: Optional[str]
    refusal_result: Optional[AnalysisResult]  # Set on validation failure

    # ── After Planner node ────────────────────────────────────────────────────
    parsers_to_run: list[str]  # e.g. ['gstr2b', 'purchase_register']

    # ── After Extractor node ──────────────────────────────────────────────────
    # Raw rows are zlib-compressed into Redis; only keys stored in state
    raw_row_keys: dict[str, str]          # parser_name → redis_key
    gstr2b_records: list[Any]             # deserialized after extractor
    pr_records: list[Any]
    gstr1_data: Optional[Any]
    gstr3b_data: Optional[Any]
    notice_record: Optional[NoticeRecord]
    parsing_warnings: list[str]
    documents_parsed: list[str]
    extractor_error: Optional[str]        # Set if critical parser fails

    # ── After Reconciler node ─────────────────────────────────────────────────
    match_results: list[MatchResult]
    matched_count: int
    fuzzy_match_count: int
    probable_match_count: int
    in_pr_not_2b_count: int
    in_2b_not_pr_count: int
    amount_mismatch_count: int
    date_mismatch_count: int
    gstin_invalid_count: int
    duplicate_in_pr_count: int
    total_pr_invoices: int
    total_2b_invoices: int
    itc_safe_inr: Decimal
    itc_at_risk_inr: Decimal
    itc_pending_confirmation_inr: Decimal
    rcm_liability_inr: Decimal
    vendor_summary: list[VendorSummary]

    # ── After Drafter node (NOTICE_RESPONSE_DRAFT only) ───────────────────────
    drafted_response: Optional[str]
    drafter_section_completeness: Optional[Decimal]  # 0.0–1.0

    # ── LLM tracking ─────────────────────────────────────────────────────────
    models_used: dict[str, str]   # node_name → model_name

    # ── After Analyst node ───────────────────────────────────────────────────
    llm_summary: str
    action_items: list[str]
    llm_confidence_raw: str       # Raw 'low'/'medium'/'high' from LLM (overridden)
    layer1_passed: bool
    layer1_issues: list[str]
    layer2_score: Decimal
    layer2_issues: list[str]
    layer3_passed: bool
    reviewer_notes: Optional[str]
    data_presence_issues: list[str]
    confidence_level: Confidence
    confidence_breakdown: ConfidenceBreakdown

    # ── After Analyst enrichment pass ────────────────────────────────────────
    itc_block_summary: list[ITCBlockSummaryItem]

    # ── After BuildResult node ────────────────────────────────────────────────
    final_result: Optional[AnalysisResult]
    started_at_ms: float   # time.perf_counter() at job start
