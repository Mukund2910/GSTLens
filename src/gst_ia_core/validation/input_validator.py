from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from pydantic import BaseModel

from gst_ia_core.models.request import (
    ErrorCode,
    TaskType,
    UnsupportedReason,
    ValidationResult,
)
from gst_ia_core.validation.file_type_sniffer import sniff_file_type
from gst_ia_core.validation.upload_security import run_upload_checks

# ── Text-intent keyword sets (zero LLM) ───────────────────────────────────────

_PORTAL_KEYWORDS = frozenset({
    'file return', 'file my return', 'submit return', 'submit on portal',
    'pay tax', 'pay penalty', 'make payment', 'file gstr', 'e-file',
    'upload on gstn', 'upload portal', 'file on gstn',
})
_ADVICE_KEYWORDS = frozenset({
    'should i', 'is it legal', 'can i claim', 'am i eligible',
    'is this allowed', 'what should i', 'would it be', 'is it ok',
    'is it fine', 'give me advice', 'recommend', 'suggest',
    'is it advisable',
})
_GST_KEYWORDS = frozenset({
    'gst', 'gstin', 'gstr', 'itc', 'invoice', 'reconcil', 'vendor',
    'notice', 'return', 'filing', 'purchase', 'supply', 'tax credit',
})

# ── Minimum invoice count ─────────────────────────────────────────────────────

_MIN_INVOICES = 10

# ── UnsupportedReason → ErrorCode map ────────────────────────────────────────

_REASON_TO_CODE: dict[UnsupportedReason, ErrorCode] = {
    UnsupportedReason.OUT_OF_DOMAIN:          ErrorCode.TASK_UNSUPPORTED_OUT_OF_DOMAIN,
    UnsupportedReason.MISSING_REQUIRED_INPUT: ErrorCode.TASK_UNSUPPORTED_MISSING_INPUT,
    UnsupportedReason.WRONG_FILE_FOR_TASK:    ErrorCode.TASK_UNSUPPORTED_WRONG_FILE,
    UnsupportedReason.UNSUPPORTED_FILE_FORMAT: ErrorCode.TASK_UNSUPPORTED_FILE_FORMAT,
    UnsupportedReason.FILE_TOO_LARGE:         ErrorCode.TASK_UNSUPPORTED_FILE_TOO_LARGE,
    UnsupportedReason.TASK_AMBIGUOUS:         ErrorCode.TASK_UNSUPPORTED_AMBIGUOUS,
    UnsupportedReason.PORTAL_ACTION_REQUEST:  ErrorCode.TASK_UNSUPPORTED_PORTAL_ACTION,
    UnsupportedReason.PERIOD_MISMATCH:        ErrorCode.TASK_UNSUPPORTED_PERIOD_MISMATCH,
    UnsupportedReason.MULTI_GSTIN_CONFLICT:   ErrorCode.TASK_UNSUPPORTED_MULTI_GSTIN,
    UnsupportedReason.INSUFFICIENT_DATA:      ErrorCode.TASK_UNSUPPORTED_INSUFFICIENT_DATA,
    UnsupportedReason.ENCRYPTION_DETECTED:    ErrorCode.TASK_UNSUPPORTED_ENCRYPTED,
    UnsupportedReason.MALFORMED_GSTR_JSON:    ErrorCode.TASK_UNSUPPORTED_MALFORMED_JSON,
    UnsupportedReason.ADVICE_REQUEST:         ErrorCode.TASK_UNSUPPORTED_ADVICE_REQUEST,
}


# ── Lightweight input DTO (task is Optional for TASK_AMBIGUOUS detection) ─────

class ValidatorInput(BaseModel):
    """Input DTO for InputValidator.validate().

    Separate from AnalysisRequest so that task=None can be passed for
    testing the TASK_AMBIGUOUS sub-reason without altering the public model.
    """
    task: Optional[TaskType] = None
    gstr2b_path: Optional[Path] = None
    purchase_register_path: Optional[Path] = None
    gstr1_path: Optional[Path] = None
    gstr3b_path: Optional[Path] = None
    notice_path: Optional[Path] = None
    period: Optional[str] = None
    query_text: str = ''


# ── Main validator ────────────────────────────────────────────────────────────

class InputValidator:
    """Pure-Python input validator — <200ms, zero LLM.

    Validates all 13 UnsupportedReason sub-cases and returns a
    ValidationResult with the specific error code on any failure.
    """

    def validate(self, inp: ValidatorInput) -> ValidationResult:
        # 1. Text-intent checks (keyword-based, zero LLM)
        if inp.query_text:
            reason = self._check_text_intent(inp.query_text)
            if reason:
                return self._fail(reason, inp.query_text[:120])

        # 2. TASK_AMBIGUOUS: no task provided
        if inp.task is None:
            return self._fail(UnsupportedReason.TASK_AMBIGUOUS, 'No task specified')

        all_paths = self._all_paths(inp)

        # 3. MISSING_REQUIRED_INPUT: task needs files but none exist on disk
        missing = self._check_missing_input(inp)
        if missing:
            return self._fail(UnsupportedReason.MISSING_REQUIRED_INPUT, missing)

        # 4. Per-file upload security checks (size → magic → encryption → XML bomb → JSON depth)
        for path in all_paths:
            failure = run_upload_checks(path)
            if failure:
                reason, detail = failure
                return self._fail(reason, detail)

        # 5. WRONG_FILE_FOR_TASK: file type incompatible with task
        wrong = self._check_task_file_match(inp)
        if wrong:
            return self._fail(UnsupportedReason.WRONG_FILE_FOR_TASK, wrong)

        # 6. MALFORMED_GSTR_JSON: JSON lacks required GSTR schema keys
        malformed = self._check_json_schema(inp)
        if malformed:
            return self._fail(UnsupportedReason.MALFORMED_GSTR_JSON, malformed)

        # 7. PERIOD_MISMATCH: JSON files cover different periods
        period_err = self._check_period_consistency(inp)
        if period_err:
            return self._fail(UnsupportedReason.PERIOD_MISMATCH, period_err)

        # 8. MULTI_GSTIN_CONFLICT: JSON files belong to different GSTINs
        gstin_err = self._check_gstin_consistency(inp)
        if gstin_err:
            return self._fail(UnsupportedReason.MULTI_GSTIN_CONFLICT, gstin_err)

        # 9. INSUFFICIENT_DATA: too few invoices in JSON input
        count_err = self._check_invoice_count(inp)
        if count_err:
            return self._fail(UnsupportedReason.INSUFFICIENT_DATA, count_err)

        return ValidationResult(is_valid=True)

    # ── Text-intent detection ─────────────────────────────────────────────────

    @staticmethod
    def _check_text_intent(text: str) -> Optional[UnsupportedReason]:
        lower = text.lower()
        for kw in _PORTAL_KEYWORDS:
            if kw in lower:
                return UnsupportedReason.PORTAL_ACTION_REQUEST
        for kw in _ADVICE_KEYWORDS:
            if kw in lower:
                return UnsupportedReason.ADVICE_REQUEST
        if not any(kw in lower for kw in _GST_KEYWORDS):
            return UnsupportedReason.OUT_OF_DOMAIN
        return None

    # ── File-path helpers ─────────────────────────────────────────────────────

    @staticmethod
    def _all_paths(inp: ValidatorInput) -> list[Path]:
        candidates = [
            inp.gstr2b_path,
            inp.purchase_register_path,
            inp.gstr1_path,
            inp.gstr3b_path,
            inp.notice_path,
        ]
        return [p for p in candidates if p is not None]

    @staticmethod
    def _check_missing_input(inp: ValidatorInput) -> Optional[str]:
        task_needs: dict[TaskType, list[Optional[Path]]] = {
            TaskType.GSTR2B_RECONCILE:         [inp.gstr2b_path, inp.purchase_register_path],
            TaskType.FILING_CONSISTENCY_CHECK:  [inp.gstr1_path, inp.gstr3b_path],
            TaskType.NOTICE_RESPONSE_DRAFT:     [inp.notice_path],
            TaskType.VENDOR_RISK_SCORE:         [inp.gstr2b_path, inp.purchase_register_path],
            TaskType.CASH_FLOW_IMPACT:          [inp.gstr2b_path, inp.purchase_register_path],
        }
        required = task_needs.get(inp.task, [])
        missing = [p for p in required if p is None or not p.exists()]
        if missing:
            return f'Task {inp.task} requires files that are absent or missing'
        return None

    @staticmethod
    def _check_task_file_match(inp: ValidatorInput) -> Optional[str]:
        if inp.task == TaskType.NOTICE_RESPONSE_DRAFT and inp.notice_path:
            ft = sniff_file_type(inp.notice_path)
            if ft != 'pdf':
                return f'NOTICE_RESPONSE_DRAFT requires PDF; got {ft!r}'
        if inp.task == TaskType.GSTR2B_RECONCILE and inp.gstr2b_path:
            ft = sniff_file_type(inp.gstr2b_path)
            if ft == 'pdf':
                return f'GSTR2B_RECONCILE requires JSON/Excel; got PDF'
        if inp.task == TaskType.FILING_CONSISTENCY_CHECK:
            for label, path in [('gstr1_path', inp.gstr1_path), ('gstr3b_path', inp.gstr3b_path)]:
                if path and sniff_file_type(path) != 'json':
                    return f'FILING_CONSISTENCY_CHECK requires JSON for {label}'
        return None

    # ── JSON schema checks ────────────────────────────────────────────────────

    @staticmethod
    def _load_json(path: Path) -> Optional[dict]:
        try:
            return json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError, json.JSONDecodeError):
            return None

    def _check_json_schema(self, inp: ValidatorInput) -> Optional[str]:
        json_paths = [p for p in [inp.gstr2b_path, inp.gstr1_path, inp.gstr3b_path]
                      if p and sniff_file_type(p) == 'json']
        for path in json_paths:
            obj = self._load_json(path)
            if obj is None:
                return f'{path.name}: cannot parse JSON'
            # Must have at least a gstin field OR a data section typical of GSTR files
            has_gstin = 'gstin' in obj
            has_data = 'data' in obj or 'b2b' in obj or 'sup_details' in obj
            if not has_gstin and not has_data:
                return f'{path.name}: missing required GSTR schema keys (gstin / data)'
        return None

    # ── Period consistency ────────────────────────────────────────────────────

    def _check_period_consistency(self, inp: ValidatorInput) -> Optional[str]:
        periods: list[tuple[str, str]] = []
        for path in [inp.gstr2b_path, inp.gstr1_path, inp.gstr3b_path]:
            if not path or sniff_file_type(path) != 'json':
                continue
            obj = self._load_json(path)
            if not obj:
                continue
            period = (
                obj.get('fp')
                or obj.get('ret_period')
                or (obj.get('data') or {}).get('rtnprd')
            )
            if period:
                periods.append((str(path.name), str(period)))
        if len(periods) >= 2:
            unique = {p for _, p in periods}
            if len(unique) > 1:
                detail = ', '.join(f'{n}={p}' for n, p in periods)
                return f'Period mismatch across files: {detail}'
        return None

    # ── GSTIN consistency ─────────────────────────────────────────────────────

    def _check_gstin_consistency(self, inp: ValidatorInput) -> Optional[str]:
        gstins: list[tuple[str, str]] = []
        for path in [inp.gstr2b_path, inp.gstr1_path, inp.gstr3b_path]:
            if not path or sniff_file_type(path) != 'json':
                continue
            obj = self._load_json(path)
            if not obj:
                continue
            gstin = obj.get('gstin') or (obj.get('data') or {}).get('gstin')
            if gstin:
                gstins.append((str(path.name), str(gstin).upper()))
        if len(gstins) >= 2:
            unique = {g for _, g in gstins}
            if len(unique) > 1:
                detail = ', '.join(f'{n}={g}' for n, g in gstins)
                return f'GSTIN conflict across files: {detail}'
        return None

    # ── Invoice count ─────────────────────────────────────────────────────────

    def _check_invoice_count(self, inp: ValidatorInput) -> Optional[str]:
        json_paths = [p for p in [inp.gstr2b_path, inp.gstr1_path]
                      if p and sniff_file_type(p) == 'json']
        if not json_paths:
            return None
        total = 0
        for path in json_paths:
            obj = self._load_json(path)
            if not obj:
                continue
            # GSTR-2B v1: b2b list of suppliers each with inv list
            b2b = obj.get('b2b') or (obj.get('data') or {}).get('b2b') or []
            for supplier in b2b:
                total += len(supplier.get('inv', []))
        if 0 < total < _MIN_INVOICES:
            return f'Only {total} B2B invoices found (minimum {_MIN_INVOICES} required)'
        return None

    # ── Result helper ─────────────────────────────────────────────────────────

    @staticmethod
    def _fail(reason: UnsupportedReason, detail: str) -> ValidationResult:
        return ValidationResult(
            is_valid=False,
            error_code=_REASON_TO_CODE[reason],
            error_message=detail,
            unsupported_reason=reason,
        )
