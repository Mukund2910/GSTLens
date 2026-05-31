"""PR format detection — deterministic signatures, fingerprint cache, and LLM fallback.

Implements Stages 2.1, 2.2, 3, and Stage 2 (complete) from
PR_Parsing_Production_Logic.md.

Public surface:
  - FormatDetectionResult           — dataclass result of detection
  - detect_known_format(preview)    — Stage 2.1: 6 signatures in order
  - compute_format_fingerprint(p)   — Stage 2.1 end: cache key derivation
  - llm_detect_columns(preview, …)  — Stage 2.2: Gemini call with feedback retry
  - ValidationResult                — Stage 3: validation outcome
  - validate_column_map(d, preview) — Stage 3: full validation
  - PRFormatDetector                — Stage 2 complete: deterministic→cache→LLM→retry
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


# ─────────────────────────────────────────────────────────────────────────────
# FormatDetectionResult
# ─────────────────────────────────────────────────────────────────────────────

class FormatDetectionResult:
    """Outcome of Stage 2 detection. Plain class (not dataclass) so its
    to_dict / from_dict round-trip exactly matches the LLM JSON contract."""

    def __init__(
        self,
        best_sheet: str,
        header_row: int,
        data_start_row: int,
        skip_row_signal: str,
        column_map: Dict[str, Optional[int]],
        company_gstin_location: Optional[Dict[str, int]] = None,
        format_detected: str = 'unknown',
        notes: str = '',
        detection_method: str = '',
        warnings: Optional[List[str]] = None,
    ) -> None:
        self.best_sheet              = best_sheet
        self.header_row              = header_row
        self.data_start_row          = data_start_row
        self.skip_row_signal         = skip_row_signal
        self.column_map              = column_map
        self.company_gstin_location  = company_gstin_location
        self.format_detected         = format_detected
        self.notes                   = notes
        self.detection_method        = detection_method
        self.warnings                = warnings or []

    def to_dict(self) -> dict:
        return {
            'best_sheet':             self.best_sheet,
            'header_row':             self.header_row,
            'data_start_row':         self.data_start_row,
            'skip_row_signal':        self.skip_row_signal,
            'column_map':             self.column_map,
            'company_gstin_location': self.company_gstin_location,
            'format_detected':        self.format_detected,
            'notes':                  self.notes,
            'detection_method':       self.detection_method,
            'warnings':               self.warnings,
        }


# ─────────────────────────────────────────────────────────────────────────────
# Signature helpers
# ─────────────────────────────────────────────────────────────────────────────

def _normalise_header(text: str) -> str:
    """Uppercase + collapse underscores/dashes/multiple whitespace to single spaces.

    Handles snake_case (`invoice_number`), kebab-case (`invoice-number`),
    and human-readable headers (`Invoice Number`) interchangeably.
    """
    s = text.upper().strip().replace('_', ' ').replace('-', ' ')
    while '  ' in s:
        s = s.replace('  ', ' ')
    return s


def _header_text_set(rows: List[list], max_rows: int = 12) -> set:
    """All text cell values in first max_rows rows, header-normalised."""
    result: set = set()
    for row in rows[:max_rows]:
        for cell in row:
            if cell and isinstance(cell, str) and cell.startswith('text:'):
                result.add(_normalise_header(cell[5:]))
    return result


def _find_col(rows: List[list], candidates: List[str], max_rows: int = 12) -> Optional[int]:
    """First 0-based column index whose header text matches any candidate."""
    candidates_upper = {_normalise_header(c) for c in candidates}
    for row in rows[:max_rows]:
        for col_idx, cell in enumerate(row):
            if cell and isinstance(cell, str) and cell.startswith('text:'):
                if _normalise_header(cell[5:]) in candidates_upper:
                    return col_idx
    return None


def _find_data_start(rows: List[list]) -> int:
    """First row where col 0 is '<date>'; fallback first row with ≥3 '<num>' cells;
    absolute fallback min(len(rows), 9)."""
    for i, row in enumerate(rows):
        if row and row[0] == '<date>':
            return i
    for i, row in enumerate(rows):
        num_count = sum(1 for c in row if c == '<num>')
        if num_count >= 3:
            return i
    return min(len(rows), 9)


def _find_gstin_cell(rows: List[list], max_rows: int = 10) -> Optional[Dict[str, int]]:
    """Return {'row': r, 'col': c} of the first GSTIN-like cell in header area."""
    for r, row in enumerate(rows[:max_rows]):
        for c, cell in enumerate(row):
            if cell and isinstance(cell, str) and cell.startswith('<gstin:'):
                return {'row': r, 'col': c}
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Stage 2.1 — Deterministic signatures (6 formats, evaluated in order)
# ─────────────────────────────────────────────────────────────────────────────

def detect_known_format(preview: Dict[str, list]) -> Optional[FormatDetectionResult]:
    """Try each known format signature in order; return first match or None."""
    if not preview:
        return None

    best_sheet = max(preview.keys(), key=lambda s: len(preview[s]))
    rows       = preview[best_sheet]
    headers    = _header_text_set(rows)
    data_start = _find_data_start(rows)
    gstin_loc  = _find_gstin_cell(rows)
    header_row = data_start - 1 if data_start > 0 else 0

    # ── 1. Tally ERP9 Voucher Register ───────────────────────────────────────
    # Signature: VCH NO / VCH. NO. / VCH TYPE + PARTICULARS + TAXABLE / TAX AMOUNT
    # Never has GSTIN column. Hard-coded column positions per doc.
    if (
        ('VCH NO' in headers or 'VCH. NO.' in headers or 'VCH TYPE' in headers)
        and 'PARTICULARS' in headers
        and ('TAXABLE' in headers or 'TAX AMOUNT' in headers)
    ):
        return FormatDetectionResult(
            best_sheet=best_sheet,
            header_row=header_row,
            data_start_row=data_start,
            skip_row_signal='blank_invoice_number',
            column_map={
                'date':           0,
                'vendor_name':    1,
                'vendor_gstin':   None,
                'invoice_number': 3,
                'taxable':        4,
                'igst':           5,
                'cgst':           6,
                'sgst':           7,
                'cess':           8,
                'total_tax':      9,
            },
            company_gstin_location=gstin_loc,
            format_detected='tally_erp9_voucher_register',
            notes='No GSTIN column. Vch No. (col 3) used as invoice number proxy.',
        )

    # ── 2. Tally Prime Purchase Register ─────────────────────────────────────
    if (
        ('SUPPLIER INVOICE NO' in headers or 'BILL NO' in headers
         or 'REF NO' in headers or 'REFERENCE NO' in headers)
        and ('PARTY NAME' in headers or 'LEDGER NAME' in headers
             or 'SUPPLIER NAME' in headers)
    ):
        return FormatDetectionResult(
            best_sheet=best_sheet,
            header_row=header_row,
            data_start_row=data_start,
            skip_row_signal='blank_invoice_number',
            column_map={
                'date':           _find_col(rows, ['DATE', 'INVOICE DATE', 'BILL DATE']),
                'vendor_name':    _find_col(rows, ['PARTY NAME', 'LEDGER NAME', 'SUPPLIER NAME']),
                'vendor_gstin':   _find_col(rows, ['GST NO', 'GSTIN', 'GST NUMBER', 'PARTY GSTIN']),
                'invoice_number': _find_col(rows, ['SUPPLIER INVOICE NO', 'BILL NO',
                                                    'REF NO', 'REFERENCE NO', 'INVOICE NO']),
                'taxable':        _find_col(rows, ['TAXABLE VALUE', 'TAXABLE AMT', 'TAXABLE']),
                'igst':           _find_col(rows, ['IGST', 'INTEGRATED TAX']),
                'cgst':           _find_col(rows, ['CGST', 'CENTRAL TAX']),
                'sgst':           _find_col(rows, ['SGST', 'SGST/UTGST', 'STATE TAX', 'UT TAX']),
                'cess':           _find_col(rows, ['CESS', 'CESS AMOUNT']),
                'total_tax':      _find_col(rows, ['TOTAL TAX', 'TAX AMOUNT', 'TOTAL GST',
                                                    'GST AMOUNT', 'TOTAL TAX AMT']),
            },
            company_gstin_location=gstin_loc,
            format_detected='tally_prime_purchase_register',
        )

    # ── 3. Busy Accounting ───────────────────────────────────────────────────
    if (
        ('PARTY' in headers or 'PARTY NAME' in headers)
        and 'BILL NO' in headers
        and ('GSTNO' in headers or 'GST REG NO' in headers
             or 'GSTIN' in headers or 'GST NUMBER' in headers)
    ):
        return FormatDetectionResult(
            best_sheet=best_sheet,
            header_row=header_row,
            data_start_row=data_start,
            skip_row_signal='total_in_name_col',
            column_map={
                'date':           _find_col(rows, ['BILL DATE', 'DATE', 'VOUCHER DATE']),
                'vendor_name':    _find_col(rows, ['PARTY NAME', 'PARTY', 'ACCOUNT NAME']),
                'vendor_gstin':   _find_col(rows, ['GSTNO', 'GST REG NO', 'GSTIN',
                                                    'GST NUMBER', 'TAX REG NO']),
                'invoice_number': _find_col(rows, ['BILL NO', 'INVOICE NO', 'VOUCHER NO',
                                                    'REF NO']),
                'taxable':        _find_col(rows, ['TAXABLE AMT', 'TAXABLE VALUE',
                                                    'BASIC AMT', 'TAXABLE']),
                'igst':           _find_col(rows, ['IGST', 'IGST AMT']),
                'cgst':           _find_col(rows, ['CGST', 'CGST AMT']),
                'sgst':           _find_col(rows, ['SGST', 'SGST/UTGST', 'SGST AMT']),
                'cess':           _find_col(rows, ['CESS', 'CESS AMT']),
                'total_tax':      _find_col(rows, ['TOTAL TAX', 'GST AMOUNT', 'TAX AMT',
                                                    'TOTAL GST AMT']),
            },
            company_gstin_location=gstin_loc,
            format_detected='busy_accounting',
            notes='Subtotal rows present — skip_row_signal=total_in_name_col applied.',
        )

    # ── 4. Zoho Books ─────────────────────────────────────────────────────────
    if (
        ('VENDOR NAME' in headers or 'SUPPLIER NAME' in headers)
        and ('BILL#' in headers or 'VENDOR INVOICE NO' in headers
             or 'PURCHASE ORDER#' in headers or 'REFERENCE NUMBER' in headers)
    ):
        return FormatDetectionResult(
            best_sheet=best_sheet,
            header_row=header_row,
            data_start_row=data_start,
            skip_row_signal='blank_invoice_number',
            column_map={
                'date':           _find_col(rows, ['DATE', 'BILL DATE', 'INVOICE DATE']),
                'vendor_name':    _find_col(rows, ['VENDOR NAME', 'SUPPLIER NAME']),
                'vendor_gstin':   _find_col(rows, ['GSTIN', 'VENDOR GSTIN', 'TAX ID',
                                                    'GSTIN/UIN']),
                'invoice_number': _find_col(rows, ['BILL#', 'VENDOR INVOICE NO',
                                                    'REFERENCE NUMBER', 'INVOICE#']),
                'taxable':        _find_col(rows, ['TAXABLE AMOUNT', 'SUB TOTAL',
                                                    'SUBTOTAL', 'TAXABLE VALUE']),
                'igst':           _find_col(rows, ['IGST', 'IGST AMOUNT']),
                'cgst':           _find_col(rows, ['CGST', 'CGST AMOUNT']),
                'sgst':           _find_col(rows, ['SGST', 'SGST AMOUNT', 'SGST/UTGST']),
                'cess':           _find_col(rows, ['CESS', 'CESS AMOUNT']),
                'total_tax':      _find_col(rows, ['TOTAL TAX', 'TAX AMOUNT', 'GST',
                                                    'TOTAL GST']),
            },
            company_gstin_location=None,   # Zoho does not include company GSTIN
            format_detected='zoho_books',
        )

    # ── 5. QuickBooks India ──────────────────────────────────────────────────
    if (
        ('VENDOR' in headers or 'SUPPLIER' in headers)
        and ('REF NO' in headers or 'BILL NO' in headers
             or 'TRANSACTION NO' in headers)
        and ('DUE DATE' in headers or 'INVOICE DATE' in headers
             or 'TXNDATE' in headers)
    ):
        return FormatDetectionResult(
            best_sheet=best_sheet,
            header_row=header_row,
            data_start_row=data_start,
            skip_row_signal='blank_invoice_number',
            column_map={
                'date':           _find_col(rows, ['INVOICE DATE', 'TXNDATE', 'DATE',
                                                    'TRANSACTION DATE']),
                'vendor_name':    _find_col(rows, ['VENDOR', 'SUPPLIER', 'VENDOR NAME']),
                'vendor_gstin':   _find_col(rows, ['GSTIN', 'VENDOR TAX ID', 'GST NO',
                                                    'TAX REGISTRATION NO']),
                'invoice_number': _find_col(rows, ['REF NO', 'BILL NO', 'TRANSACTION NO',
                                                    'REFERENCE', 'INVOICE NO']),
                'taxable':        _find_col(rows, ['TAXABLE AMOUNT', 'AMOUNT', 'SUBTOTAL']),
                'igst':           _find_col(rows, ['IGST', 'IGST AMOUNT']),
                'cgst':           _find_col(rows, ['CGST', 'CGST AMOUNT']),
                'sgst':           _find_col(rows, ['SGST', 'SGST AMOUNT']),
                'cess':           _find_col(rows, ['CESS']),
                'total_tax':      _find_col(rows, ['TOTAL TAX', 'TAX AMOUNT', 'GST AMOUNT']),
            },
            company_gstin_location=gstin_loc,
            format_detected='quickbooks_india',
            notes='US date format possible (MM/DD/YYYY) — date parser will handle.',
        )

    # ── 6. Generic custom Excel — fallback to skip LLM when standard names exist
    has_invoice_col = any(h in headers for h in [
        'INVOICE NO', 'INVOICE NUMBER', 'INV NO', 'BILL NUMBER', 'BILL NO'
    ])
    has_vendor_col = any(h in headers for h in [
        'VENDOR', 'VENDOR NAME', 'SUPPLIER', 'PARTY', 'PARTY NAME'
    ])
    has_amount_col = any(h in headers for h in [
        'TAXABLE', 'TAXABLE VALUE', 'TAXABLE AMOUNT', 'BASIC AMOUNT'
    ])
    if has_invoice_col and has_vendor_col and has_amount_col:
        return FormatDetectionResult(
            best_sheet=best_sheet,
            header_row=header_row,
            data_start_row=data_start,
            skip_row_signal='blank_invoice_number',
            column_map={
                'date':           _find_col(rows, ['DATE', 'INVOICE DATE', 'BILL DATE',
                                                    'PURCHASE DATE']),
                'vendor_name':    _find_col(rows, ['VENDOR NAME', 'VENDOR', 'SUPPLIER',
                                                    'PARTY NAME', 'PARTY']),
                'vendor_gstin':   _find_col(rows, ['GSTIN', 'GST NO', 'VENDOR GSTIN',
                                                    'SUPPLIER GSTIN', 'TAX ID']),
                'invoice_number': _find_col(rows, ['INVOICE NO', 'INVOICE NUMBER', 'INV NO',
                                                    'BILL NO', 'BILL NUMBER', 'REF NO']),
                'taxable':        _find_col(rows, ['TAXABLE VALUE', 'TAXABLE AMOUNT',
                                                    'TAXABLE', 'BASIC AMOUNT']),
                'igst':           _find_col(rows, ['IGST', 'IGST AMOUNT', 'INTEGRATED TAX']),
                'cgst':           _find_col(rows, ['CGST', 'CGST AMOUNT', 'CENTRAL TAX']),
                'sgst':           _find_col(rows, ['SGST', 'SGST AMOUNT', 'SGST/UTGST',
                                                    'STATE TAX']),
                'cess':           _find_col(rows, ['CESS', 'CESS AMOUNT']),
                'total_tax':      _find_col(rows, ['TOTAL TAX', 'TAX AMOUNT', 'GST AMOUNT',
                                                    'TOTAL GST']),
            },
            company_gstin_location=gstin_loc,
            format_detected='generic_custom_excel',
        )

    return None


# ─────────────────────────────────────────────────────────────────────────────
# Format fingerprint — cache key (Stage 2.1 end)
# ─────────────────────────────────────────────────────────────────────────────

def compute_format_fingerprint(preview: Dict[str, list]) -> str:
    """Hash of structural pattern (sheet name + text cells in first 10 rows).

    Same ERP + same export settings = same fingerprint across all months.
    Returns first 20 chars of SHA-256 hex.
    """
    if not preview:
        return hashlib.sha256(b'').hexdigest()[:20]

    best_sheet = max(preview.keys(), key=lambda s: len(preview[s]))
    rows       = preview[best_sheet]

    components: List[str] = [best_sheet]
    for row in rows[:10]:
        text_cells = [c for c in row if c and isinstance(c, str) and c.startswith('text:')]
        if text_cells:
            components.append('|'.join(text_cells))

    fingerprint_input = '::'.join(components)
    return hashlib.sha256(fingerprint_input.encode()).hexdigest()[:20]


# ─────────────────────────────────────────────────────────────────────────────
# Stage 2.2 — LLM column detection (Gemini-backed, doc prompt verbatim)
# ─────────────────────────────────────────────────────────────────────────────

_DETECTION_PROMPT_TEMPLATE = """You are mapping an Indian GST purchase register file to standard fields.
No financial amounts are shown — only cell types and positions.

Cell notation:
  <date>         = a date value
  <num>          = a numeric/amount value
  <gstin:XX...>  = looks like a 15-character Indian GSTIN
  text:XYZ       = literal text (truncated to 25 chars)
  null           = empty cell

All sheets in this workbook: {all_sheets}
Showing sheet: "{sheet_name}"

{rows_block}

Respond with a JSON object ONLY. No prose. No markdown. No explanation.
The response must be valid JSON matching exactly this structure:

{{
  "best_sheet": "<name of sheet containing purchase invoice data>",
  "header_row": <0-based row index of the main column header row>,
  "data_start_row": <0-based row index of the FIRST actual data row>,
  "skip_row_signal": "<one of: blank_invoice_number | total_in_name_col | end_of_file>",
  "company_gstin_location": {{"row": <int>, "col": <int>}},
  "column_map": {{
    "date": <col_index or null>,
    "vendor_name": <col_index or null>,
    "vendor_gstin": <col_index or null>,
    "invoice_number": <col_index or null>,
    "taxable": <col_index or null>,
    "igst": <col_index or null>,
    "cgst": <col_index or null>,
    "sgst": <col_index or null>,
    "cess": <col_index or null>,
    "total_tax": <col_index or null>
  }},
  "notes": "<brief description of format observed>"
}}

Rules:
- invoice_number must not be null — it is always required
- Set vendor_gstin to null if no GSTIN column exists (common in Tally ERP9)
- data_start_row is the first row with actual invoice data — not a header row
- skip_row_signal: choose blank_invoice_number if total rows have blank invoice col;
  total_in_name_col if vendor name col says "Total"/"Grand Total" on summary rows
- company_gstin_location: the cell containing the company's own GSTIN (not vendor GSTINs)
  Set to null if not visible in the first 30 rows
- All column indices are 0-based"""


_MARKDOWN_FENCE_OPEN  = re.compile(r'^```[a-z]*\n?', flags=re.MULTILINE)
_MARKDOWN_FENCE_CLOSE = re.compile(r'\n?```$',       flags=re.MULTILINE)


# PR column detection is the single LLM task in the project that justifies a
# paid-tier model: a misclassified column silently corrupts every downstream
# rupee value, every match decision, and every regulatory total. The
# deterministic signatures in detect_known_format() handle the six common ERP
# formats for free; the fingerprint cache (PRFormatDetector) ensures the paid
# call fires at most ONCE per unique file layout and is reused for 30 days.
# Free-tier 'flash-lite' produced off-by-one and wrong-column errors on the
# unknown-format long tail; Pro is the correct tier for this gate.
_LLM_COLUMN_DETECT_MODEL = 'gemini-2.5-pro'


def llm_detect_columns(
    preview: Dict[str, list],
    feedback: Optional[str] = None,
) -> dict:
    """Call the LLM (Gemini Pro) to detect column layout. Returns parsed dict.

    Paid-tier gate: called only when both deterministic signature matching AND
    the fingerprint cache miss. The result is cached for 30 days by
    PRFormatDetector — never call this in a loop or for bulk classification.

    Raises:
      RuntimeError on API call failure.
      ValueError   on JSON parse failure (with raw response excerpt).
      RuntimeError if Gemini SDK or API key is not available.

    feedback: optional string with prior validation problems; prepended on retry.
    """
    if not preview:
        raise ValueError('Empty preview — cannot call LLM column detection.')

    api_key = os.environ.get('GSTIA_GOOGLE_API_KEY') or os.environ.get('GOOGLE_API_KEY')
    if not api_key:
        raise RuntimeError(
            'No Gemini API key found (GSTIA_GOOGLE_API_KEY or GOOGLE_API_KEY required).'
        )
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError as exc:
        raise RuntimeError(
            'langchain-google-genai not installed; cannot perform LLM detection.'
        ) from exc

    best_sheet = max(preview.keys(), key=lambda s: len(preview[s]))
    rows       = preview[best_sheet]

    rows_block = ''
    for i, row in enumerate(rows):
        rows_block += f'Row {i:2d}: {json.dumps(row)}\n'

    if feedback:
        feedback_block = (
            f'\nPrevious attempt produced an invalid result:\n{feedback}\n'
            f'Please correct these issues in your response.\n\n'
        )
    else:
        feedback_block = ''

    prompt = feedback_block + _DETECTION_PROMPT_TEMPLATE.format(
        all_sheets=list(preview.keys()),
        sheet_name=best_sheet,
        rows_block=rows_block,
    )

    try:
        client = ChatGoogleGenerativeAI(
            model=_LLM_COLUMN_DETECT_MODEL,
            google_api_key=api_key,
            max_output_tokens=600,
        )
        response = client.invoke([{'role': 'user', 'content': prompt}])
        raw = getattr(response, 'content', str(response)).strip()
    except Exception as exc:
        raise RuntimeError(f'LLM API call failed: {exc}') from exc

    # Strip accidental markdown fences
    raw = _MARKDOWN_FENCE_OPEN.sub('', raw)
    raw = _MARKDOWN_FENCE_CLOSE.sub('', raw)
    raw = raw.strip()

    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(
            f'LLM returned non-JSON response.\n'
            f'Parse error: {e}\n'
            f'Raw response (first 300 chars): {raw[:300]}'
        )


# ─────────────────────────────────────────────────────────────────────────────
# Stage 3 — Column map validation
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class ValidationResult:
    is_valid: bool
    problems: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


_VALID_SKIP_SIGNALS = {'blank_invoice_number', 'total_in_name_col', 'end_of_file'}


def validate_column_map(result_dict: dict, preview: Dict[str, list]) -> ValidationResult:
    """Validate a FormatDetectionResult dict against the actual preview.

    Blocking checks → problems; non-blocking → warnings.
    Returns ValidationResult; consumer decides whether to act on warnings.
    """
    problems: List[str] = []
    warnings: List[str] = []

    sheet_name  = result_dict.get('best_sheet')
    col_map     = result_dict.get('column_map') or {}
    data_start  = result_dict.get('data_start_row', 0)
    skip_signal = result_dict.get('skip_row_signal', 'blank_invoice_number')

    # ── Sheet existence ──────────────────────────────────────────────────────
    if sheet_name not in preview:
        problems.append(
            f'Sheet "{sheet_name}" not found in file. '
            f'Available sheets: {list(preview.keys())}'
        )
        return ValidationResult(False, problems, warnings)

    rows = preview[sheet_name]

    # ── data_start_row in range ──────────────────────────────────────────────
    if not isinstance(data_start, int) or data_start >= len(rows):
        problems.append(
            f'data_start_row={data_start} is beyond available rows '
            f'(file has {len(rows)} rows in preview)'
        )
        return ValidationResult(False, problems, warnings)

    data_rows = rows[data_start:data_start + 8]
    if not data_rows:
        problems.append('No data rows found after data_start_row')
        return ValidationResult(False, problems, warnings)

    max_col_count = max((len(row) for row in data_rows), default=0)

    # ── Required field: invoice_number ───────────────────────────────────────
    inv_col = col_map.get('invoice_number')
    if inv_col is None:
        problems.append(
            'invoice_number column not identified — this is the only required '
            'field. Cannot proceed without it.'
        )

    # ── All non-null indices: int, ≥0, < row width ──────────────────────────
    for field_name, col_idx in col_map.items():
        if col_idx is None:
            continue
        if not isinstance(col_idx, int) or isinstance(col_idx, bool):
            problems.append(f'{field_name} column index is not an integer: {col_idx!r}')
            continue
        if col_idx < 0:
            problems.append(f'{field_name} column index is negative: {col_idx}')
            continue
        if col_idx >= max_col_count:
            problems.append(
                f'{field_name} column index {col_idx} exceeds row width {max_col_count}'
            )

    if problems:
        return ValidationResult(False, problems, warnings)

    # ── Date column must contain <date> in ≥1 of first 5 data rows ──────────
    date_col = col_map.get('date')
    if date_col is not None:
        date_hits = sum(
            1 for row in data_rows[:5]
            if date_col < len(row) and row[date_col] == '<date>'
        )
        if date_hits == 0:
            sample = [row[date_col] if date_col < len(row) else None
                      for row in data_rows[:5]]
            problems.append(
                f'date column (col {date_col}) contains no <date> values in the '
                f'first 5 data rows. Column content: {sample}'
            )
        elif date_hits < 3:
            warnings.append(
                f'date column (col {date_col}) contains <date> in only '
                f'{date_hits}/5 data rows. Some rows may have blank dates.'
            )

    # ── Taxable column must contain <num> in ≥2 of first 5 data rows ────────
    taxable_col = col_map.get('taxable')
    if taxable_col is not None:
        num_hits = sum(
            1 for row in data_rows[:5]
            if taxable_col < len(row) and row[taxable_col] == '<num>'
        )
        if num_hits < 2:
            problems.append(
                f'taxable column (col {taxable_col}) contains <num> in only '
                f'{num_hits}/5 data rows. This may be the wrong column.'
            )

    # ── invoice_number column must be non-blank in ≥2 of first 5 data rows ──
    if inv_col is not None:
        inv_hits = sum(
            1 for row in data_rows[:5]
            if inv_col < len(row) and row[inv_col] is not None
        )
        if inv_hits < 2:
            problems.append(
                f'invoice_number column (col {inv_col}) is blank in most data rows. '
                f'data_start_row={data_start} may be wrong (pointing at header/total rows).'
            )

    # ── Off-by-one detector ──────────────────────────────────────────────────
    if data_start > 0 and data_start - 1 < len(rows):
        prev_row = rows[data_start - 1]
        prev_date = (
            date_col is not None
            and date_col < len(prev_row)
            and prev_row[date_col] == '<date>'
        )
        if prev_date:
            warnings.append(
                f'Row {data_start - 1} also looks like a data row '
                f'(contains a <date> in the date column). '
                f'data_start_row may be off by 1.'
            )

    # ── skip_row_signal sanity ───────────────────────────────────────────────
    if skip_signal not in _VALID_SKIP_SIGNALS:
        warnings.append(
            f'skip_row_signal "{skip_signal}" is not recognised. '
            f'Valid values: {_VALID_SKIP_SIGNALS}. Defaulting to blank_invoice_number.'
        )

    return ValidationResult(len(problems) == 0, problems, warnings)


# ─────────────────────────────────────────────────────────────────────────────
# Stage 2 (complete) — Detection pipeline with cache and retry
# ─────────────────────────────────────────────────────────────────────────────

class PRFormatDetector:
    """Full PR format detection pipeline.

    Order of attempts:
      1. detect_known_format()  → validate_column_map() → return if valid
      2. cache.get(fingerprint) → validate (file may have changed) → return if valid
      3. llm_detect_columns()   → validate
      4. llm_detect_columns(feedback=problems) → validate (one retry)
      5. Cache the validated LLM result for future runs.

    Raises ValueError if detection still fails after the retry.
    """

    _CACHE_TTL_SECONDS = 86400 * 30   # 30 days

    def __init__(self, cache: Optional[Any] = None) -> None:
        """cache: any object with .get(key) and .set(key, value, ttl=...) methods."""
        self._cache = cache

    def detect(self, preview: Dict[str, list]) -> FormatDetectionResult:
        # ── 2a: Deterministic ────────────────────────────────────────────────
        fallback_notes: Optional[str] = None
        det = detect_known_format(preview)
        if det is not None:
            det_dict   = det.to_dict()
            validation = validate_column_map(det_dict, preview)
            if validation.is_valid:
                det_dict['detection_method'] = 'deterministic'
                det_dict['warnings']         = validation.warnings
                return self._dict_to_result(det_dict)
            fallback_notes = (
                f'Deterministic detection ({det.format_detected}) failed validation: '
                f'{validation.problems}. Falling back to LLM.'
            )

        # ── 2b: Cache ────────────────────────────────────────────────────────
        fingerprint = compute_format_fingerprint(preview)
        if self._cache is not None:
            cached = self._cache.get(f'pr_col_map:{fingerprint}')
            if cached is not None:
                cached_dict = json.loads(cached) if isinstance(cached, str) else dict(cached)
                validation = validate_column_map(cached_dict, preview)
                if validation.is_valid:
                    cached_dict['detection_method'] = 'cache_hit'
                    cached_dict['warnings']         = validation.warnings
                    return self._dict_to_result(cached_dict)

        # ── 2c: LLM ──────────────────────────────────────────────────────────
        try:
            llm_result = llm_detect_columns(preview)
        except (ValueError, RuntimeError) as exc:
            raise ValueError(
                f'LLM detection failed: {exc}\n'
                f'Notes: {fallback_notes or "No deterministic match found."}'
            ) from exc

        if llm_result is None:
            raise ValueError('LLM returned null — cannot detect column layout.')

        validation = validate_column_map(llm_result, preview)

        # ── 2d: One retry with feedback ──────────────────────────────────────
        if not validation.is_valid:
            feedback = '\n'.join(validation.problems)
            try:
                llm_result = llm_detect_columns(preview, feedback=feedback)
            except (ValueError, RuntimeError) as exc:
                raise ValueError(
                    f'LLM retry failed: {exc}\n'
                    f'Original validation problems: {validation.problems}'
                ) from exc
            if llm_result is None:
                raise ValueError(
                    f'LLM retry returned null.\n'
                    f'Original validation problems: {validation.problems}'
                )
            validation = validate_column_map(llm_result, preview)
            if not validation.is_valid:
                raise ValueError(
                    f'Column map invalid after LLM retry.\n'
                    f'Problems: {validation.problems}\n'
                    f'The file format may be too unusual for automatic detection. '
                    f'Please contact support with this file.'
                )

        llm_result['detection_method'] = 'llm'
        llm_result['warnings']         = validation.warnings
        if self._cache is not None:
            try:
                self._cache.set(
                    f'pr_col_map:{fingerprint}',
                    json.dumps(llm_result),
                    ttl=self._CACHE_TTL_SECONDS,
                )
            except Exception:
                pass  # cache write failures must never break detection

        return self._dict_to_result(llm_result)

    @staticmethod
    def _dict_to_result(d: dict) -> FormatDetectionResult:
        return FormatDetectionResult(
            best_sheet=d['best_sheet'],
            header_row=d.get('header_row', 0),
            data_start_row=d['data_start_row'],
            skip_row_signal=d.get('skip_row_signal', 'blank_invoice_number'),
            column_map=d['column_map'],
            company_gstin_location=d.get('company_gstin_location'),
            format_detected=d.get('format_detected', 'unknown'),
            notes=d.get('notes', ''),
            detection_method=d.get('detection_method', ''),
            warnings=d.get('warnings') or [],
        )
