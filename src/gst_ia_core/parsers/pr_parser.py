"""Purchase-register parser — production pipeline per PR_Parsing_Production_Logic.md.

Public surface:
  - cell_type_hint(val)                      → Stage 1.3
  - build_preview(file_path, file_type=None) → Stage 1.3
  - parse_date_robust(val, dayfirst=True)    → Stage 4.1
  - parse_amount_robust(val)                 → Stage 4.2 (decimal-safe)
  - should_skip_row(row, col_map, signal, i) → Stage 4.3
  - ExtractionReport                          → Stage 4.4
  - extract_pr_records_excel(path, detection) → Stage 4.4
  - extract_pr_records_csv(path,   detection) → Stage 4.5
  - parse_purchase_register(path, period_year=None, period_month=None, cache=None) → Stage 6

Companion modules:
  - pr_file_detector  → magic-bytes + CSV encoding/delimiter detection
  - pr_format_detector → deterministic + LLM detection with validation
  - pr_validator       → record-level Stage 5 anomalies
  - pr_invoice         → Invoice dataclass + to_invoice_record adapter
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date as _date_cls, datetime as _datetime_cls, timedelta as _timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, List, Optional

import openpyxl
from dateutil import parser as _dateutil_parser

from gst_ia_core.parsers.pr_invoice import Invoice


# ─────────────────────────────────────────────────────────────────────────────
# Shared constants
# ─────────────────────────────────────────────────────────────────────────────

_GSTIN_RE = re.compile(r'^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]$')


# ─────────────────────────────────────────────────────────────────────────────
# Stage 1.3 — Type-hinted preview
# ─────────────────────────────────────────────────────────────────────────────

_AMOUNT_STRIP_RE = re.compile(r'[₹Rs.,\s]')
_AMOUNT_NUM_RE   = re.compile(r'^-?\d+(\.\d+)?$')


def cell_type_hint(val: Any) -> Optional[str]:
    """Return a type descriptor for a raw cell value.

    Reveals only structure, never actual amounts or invoice numbers:
      - None                  → None
      - bool                  → 'text:True' / 'text:False'  (bool guard FIRST)
      - datetime/date         → '<date>'
      - int/float             → '<num>'
      - GSTIN string          → '<gstin:XXXXXX...>'  (first 6 chars only)
      - Date-formatted string → '<date>'  (CSV cells arrive as strings)
      - Amount-like string    → '<num>'
      - Any other text        → 'text:{first 25 chars}'
    """
    if val is None:
        return None
    if isinstance(val, bool):
        return f'text:{val}'
    if isinstance(val, (_datetime_cls, _date_cls)):
        return '<date>'
    if isinstance(val, (int, float)):
        return '<num>'
    s = str(val).strip()
    if not s:
        return None
    s_upper = s.upper()
    if _GSTIN_RE.match(s_upper):
        return f'<gstin:{s_upper[:6]}...>'
    # Date-formatted strings (CSV cells arrive as strings). Guarded by a
    # separator/named-month check to avoid mis-typing pure numeric IDs.
    if any(sep in s for sep in '/-.') or any(m in s_upper for m in (
        'JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC',
    )):
        if parse_date_robust(s) is not None:
            return '<date>'
    cleaned = _AMOUNT_STRIP_RE.sub('', s)
    if cleaned and _AMOUNT_NUM_RE.match(cleaned):
        return '<num>'
    return f'text:{s[:25]}'


def build_preview(file_path, file_type: Optional[str] = None) -> dict:
    """Return {sheet_name: [row_hints, ...]} for the first 30 rows of every sheet."""
    from gst_ia_core.parsers.pr_file_detector import detect_file_type
    if file_type is None:
        file_type = detect_file_type(file_path)
    if file_type in ('xlsx', 'xls'):
        return _build_excel_preview(file_path)
    if file_type == 'csv':
        return _build_csv_preview(file_path)
    if file_type == 'ods':
        return _build_ods_preview(file_path)
    raise ValueError(f'Unsupported file type: {file_type}')


def _build_excel_preview(file_path) -> dict:
    wb = openpyxl.load_workbook(Path(file_path), read_only=True, data_only=True)
    sheets: dict = {}
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows = []
            for row in ws.iter_rows(min_row=1, max_row=30, values_only=True):
                hints = [cell_type_hint(c) for c in row]
                while hints and hints[-1] is None:
                    hints.pop()
                if any(h is not None for h in hints):
                    rows.append(hints)
            if rows:
                sheets[sheet_name] = rows
    finally:
        wb.close()
    return sheets


def _build_csv_preview(file_path) -> dict:
    from gst_ia_core.parsers.pr_file_detector import detect_csv_encoding_and_delimiter
    encoding, delimiter = detect_csv_encoding_and_delimiter(file_path)
    raw = Path(file_path).read_bytes()
    if raw.startswith(b'\xef\xbb\xbf'):
        raw = raw[3:]
    content = raw.decode(encoding, errors='replace')
    reader = csv.reader(io.StringIO(content), delimiter=delimiter)
    rows = []
    for i, row in enumerate(reader):
        if i >= 30:
            break
        hints = [cell_type_hint(c) for c in row]
        while hints and hints[-1] is None:
            hints.pop()
        if any(h is not None for h in hints):
            rows.append(hints)
    return {'Sheet1': rows}


def _build_ods_preview(file_path) -> dict:
    try:
        import ezodf  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            'ezodf required for ODS support: pip install ezodf'
        ) from exc
    doc = ezodf.opendoc(str(file_path))
    sheets: dict = {}
    for sheet in doc.sheets:
        rows = []
        for row_idx in range(min(30, sheet.nrows())):
            hints = []
            for col_idx in range(sheet.ncols()):
                cell = sheet[row_idx, col_idx]
                hints.append(cell_type_hint(cell.value))
            while hints and hints[-1] is None:
                hints.pop()
            if any(h is not None for h in hints):
                rows.append(hints)
        if rows:
            sheets[sheet.name] = rows
    return sheets


# ─────────────────────────────────────────────────────────────────────────────
# Stage 4.1 — Universal date parser
# ─────────────────────────────────────────────────────────────────────────────

_EXCEL_EPOCH = _date_cls(1899, 12, 30)
_SENTINEL_NONE_STRINGS = frozenset({'nan', 'none', 'null', 'n/a', '-'})
_YYYYMMDD_RE = re.compile(r'^\d{8}$')
_DATE_FORMATS = (
    '%d/%m/%Y', '%d-%m-%Y',
    '%Y-%m-%d',
    '%d/%m/%y', '%d-%m-%y',
    '%d-%b-%Y', '%d/%b/%Y',
    '%d-%b-%y', '%d/%b/%y',
    '%d %b %Y', '%d %B %Y',
    '%d.%m.%Y', '%d.%m.%y',
    '%Y%m%d',
    '%m/%d/%Y',
    '%B %d, %Y',
)


def parse_date_robust(val: Any, fallback_dayfirst: bool = True) -> Optional[_date_cls]:
    """Parse a date from any representation found in Indian accounting software.

    Returns a `datetime.date` or `None`. Never raises.
    bool guard FIRST (bool is a subclass of int).
    """
    if val is None:
        return None
    if isinstance(val, bool):
        return None
    if isinstance(val, _datetime_cls):
        return val.date()
    if isinstance(val, _date_cls):
        return val
    if isinstance(val, (int, float)):
        serial = int(val)
        if 1 <= serial <= 109574:
            return _EXCEL_EPOCH + _timedelta(days=serial)
        return None
    s = str(val).strip()
    if not s or s.lower() in _SENTINEL_NONE_STRINGS:
        return None
    if s.isdigit():
        n = int(s)
        if 1 <= n <= 109574:
            return _EXCEL_EPOCH + _timedelta(days=n)
    if _YYYYMMDD_RE.match(s):
        try:
            return _date_cls(int(s[:4]), int(s[4:6]), int(s[6:8]))
        except ValueError:
            pass
    for fmt in _DATE_FORMATS:
        try:
            return _datetime_cls.strptime(s, fmt).date()
        except ValueError:
            continue
    try:
        return _dateutil_parser.parse(s, dayfirst=fallback_dayfirst).date()
    except Exception:
        return None


# ─────────────────────────────────────────────────────────────────────────────
# Stage 4.2 — Amount parser
# ─────────────────────────────────────────────────────────────────────────────

# NOTE: deviation from PR_Parsing_Production_Logic.md Stage 4.2.
# The doc's literal regex `r'[₹Rs.()\s,]'` is a character class that strips ALL dots,
# including decimal separators (e.g. 'Rs.1,23,456.50' → '12345650', wrong by 100×).
# That contradicts the doc's stated rule "Zero tolerance for wrong amounts".
# We therefore strip the 'Rs.' / 'INR' prefix as a unit and then strip currency
# symbols, commas, spaces, and parentheses — preserving the decimal point inside
# the number.
_AMOUNT_PREFIX_RE = re.compile(r'^\s*(?:Rs\.?|INR)\s*', re.IGNORECASE)
_AMOUNT_CLEAN_RE  = re.compile(r'[₹$£€()\s,]')


def parse_amount_robust(val: Any) -> Decimal:
    """Parse a monetary amount to Decimal. Never raises.

    Returns Decimal('0') for unparseable values.
    Handles: ₹/$/£/€/Rs./INR prefix, commas, spaces, parentheses-negative,
    trailing minus.
    """
    if val is None:
        return Decimal('0')
    if isinstance(val, bool):
        return Decimal('0')
    if isinstance(val, Decimal):
        return val
    if isinstance(val, (int, float)):
        try:
            return Decimal(str(val))
        except InvalidOperation:
            return Decimal('0')
    s = str(val).strip()
    if not s:
        return Decimal('0')
    is_negative = s.startswith('(') and s.endswith(')')
    s = _AMOUNT_PREFIX_RE.sub('', s)
    s = _AMOUNT_CLEAN_RE.sub('', s)
    if not s or s in ('-', '.'):
        return Decimal('0')
    if s.endswith('-'):
        s = '-' + s[:-1]
    try:
        result = Decimal(s)
        return -result if is_negative else result
    except InvalidOperation:
        return Decimal('0')


# ─────────────────────────────────────────────────────────────────────────────
# Stage 4.3 — Row-level skip logic
# ─────────────────────────────────────────────────────────────────────────────

_HEADER_REPETITION_TOKENS = frozenset({
    'INVOICE NO', 'INVOICE NUMBER', 'VCH NO', 'BILL NO',
    'REF NO', 'REFERENCE NO', 'INV NO',
})
_TOTAL_NAME_PREFIXES = ('TOTAL', 'GRAND TOTAL', 'SUB TOTAL', 'SUBTOTAL', 'NET TOTAL')
_TOTAL_NAME_EXACT    = frozenset({'TOTAL', 'GRAND TOTAL', 'SUBTOTAL', 'SUB TOTAL'})


def should_skip_row(
    row: list,
    col_map: dict,
    skip_signal: str,
    row_idx: int,
) -> tuple:
    """Return (should_skip, reason).

    Handles blank rows, repeated headers, signal-driven blank-inv or total-row
    skips, the universal total-row catch, and group-header rows.
    """
    def get_cell(field_name: str) -> Any:
        col = col_map.get(field_name)
        if col is None or col >= len(row):
            return None
        return row[col]

    inv_num   = str(get_cell('invoice_number') or '').strip()
    vend_name = str(get_cell('vendor_name')   or '').strip()
    date_val  = get_cell('date')
    taxable   = get_cell('taxable')

    if all(c is None or str(c).strip() == '' for c in row):
        return True, 'blank_row'

    if inv_num.upper() in _HEADER_REPETITION_TOKENS:
        return True, 'header_repetition'

    if skip_signal == 'blank_invoice_number' and not inv_num:
        return True, 'blank_invoice_number'

    vend_upper = vend_name.upper().strip()
    if skip_signal == 'total_in_name_col':
        if any(vend_upper.startswith(t) for t in _TOTAL_NAME_PREFIXES):
            return True, 'total_row'

    if vend_upper in _TOTAL_NAME_EXACT and not inv_num:
        return True, 'total_row'

    if vend_name and not inv_num and date_val is None and taxable is None:
        return True, 'group_header_row'

    return False, ''


# ─────────────────────────────────────────────────────────────────────────────
# Stage 4.4–4.5 — Row extraction with ExtractionReport
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class ExtractionReport:
    """Per-file extraction outcome (Stage 4.4)."""
    records_extracted:  int = 0
    rows_skipped_total: int = 0
    skip_reasons:       dict = field(default_factory=dict)
    warnings:           List[str] = field(default_factory=list)
    errors:             List[str] = field(default_factory=list)


def _bump_reason(skip_reasons: dict, reason: str) -> None:
    skip_reasons[reason] = skip_reasons.get(reason, 0) + 1


def _extract_company_gstin_excel(ws, gstin_location: Optional[dict]) -> str:
    """Read the company GSTIN cell pointed at by detection.company_gstin_location."""
    if not gstin_location:
        return ''
    target_row = gstin_location.get('row')
    target_col = gstin_location.get('col')
    if target_row is None or target_col is None:
        return ''
    for row_idx, row in enumerate(ws.iter_rows(values_only=True)):
        if row_idx == target_row:
            val = row[target_col] if target_col < len(row) else None
            return str(val or '').strip()
        if row_idx > target_row:
            break
    return ''


def _build_invoice_from_row(
    row: list,
    col_map: dict,
    row_idx: int,
    warnings: List[str],
    errors: List[str],
    skip_reasons: dict,
) -> Optional[Invoice]:
    """Shared between Excel and CSV extractors. Returns Invoice or None.

    A None return means the row was logged and skipped (errors/skip_reasons updated).
    """
    def get(field_name: str) -> Any:
        col = col_map.get(field_name)
        if col is None:
            return None
        return row[col] if col < len(row) else None

    inv_num   = str(get('invoice_number') or '').strip()
    vend_name = str(get('vendor_name')   or '').strip()

    if not inv_num:
        errors.append(
            f'Row {row_idx}: no invoice_number, skipped. vendor={vend_name!r}'
        )
        _bump_reason(skip_reasons, 'missing_invoice_number')
        return None

    invoice_date = parse_date_robust(get('date'))
    if invoice_date is None:
        errors.append(
            f'Row {row_idx}: unparseable date "{get("date")}", '
            f'invoice={inv_num!r}, vendor={vend_name!r}. Row skipped.'
        )
        _bump_reason(skip_reasons, 'unparseable_date')
        return None

    gstin_raw = str(get('vendor_gstin') or '').strip().upper()
    vendor_gstin = gstin_raw if _GSTIN_RE.match(gstin_raw) else ''
    if gstin_raw and not vendor_gstin:
        warnings.append(
            f'Row {row_idx}: vendor_gstin "{gstin_raw}" failed format check '
            f'for invoice {inv_num!r}. Treating as no-GSTIN row.'
        )

    igst    = parse_amount_robust(get('igst'))
    cgst    = parse_amount_robust(get('cgst'))
    sgst    = parse_amount_robust(get('sgst'))
    cess    = parse_amount_robust(get('cess'))
    taxable = parse_amount_robust(get('taxable'))
    total_tax = igst + cgst + sgst + cess

    if total_tax == Decimal('0') and col_map.get('total_tax') is not None:
        tt = parse_amount_robust(get('total_tax'))
        if tt > Decimal('0'):
            total_tax = tt

    if col_map.get('total_tax') is not None and (igst + cgst + sgst + cess) > Decimal('0'):
        col_total = parse_amount_robust(get('total_tax'))
        computed  = igst + cgst + sgst + cess
        if col_total > Decimal('0') and abs(col_total - computed) > Decimal('1'):
            warnings.append(
                f'Row {row_idx} invoice {inv_num!r}: total_tax column ({col_total}) '
                f'differs from computed igst+cgst+sgst+cess ({computed}). '
                f'Using computed value.'
            )

    if taxable < Decimal('0'):
        warnings.append(
            f'Row {row_idx} invoice {inv_num!r}: negative taxable value {taxable}. '
            f'Included but flagged.'
        )
    if total_tax < Decimal('0'):
        warnings.append(
            f'Row {row_idx} invoice {inv_num!r}: negative total_tax {total_tax}. '
            f'Included but flagged.'
        )

    return Invoice(
        source='purchase_register',
        vendor_gstin=vendor_gstin,
        vendor_name=vend_name,
        invoice_number=inv_num,
        invoice_date=invoice_date,
        supply_type='B2B',
        taxable_value=taxable,
        igst=igst, cgst=cgst, sgst=sgst, cess=cess,
        total_tax=total_tax,
        total_value=taxable + total_tax,
        itc_available=True,
        itc_eligible_amount=total_tax,
        is_reverse_charge=False,
        itc_blocked_reason=None,
        filing_date=None,
    )


def extract_pr_records_excel(file_path, detection) -> tuple:
    """Extract Invoice records from an Excel PR file.

    Returns (records, company_gstin, report).
    """
    wb = openpyxl.load_workbook(Path(file_path), read_only=True, data_only=True)
    try:
        ws = wb[detection.best_sheet]
        company_gstin = _extract_company_gstin_excel(ws, detection.company_gstin_location)
    except KeyError:
        wb.close()
        raise

    col_map      = detection.column_map
    skip_signal  = detection.skip_row_signal
    records: List[Invoice] = []
    skip_reasons: dict = {}
    warnings: List[str] = []
    errors:   List[str] = []

    for absolute_idx, raw_row in enumerate(ws.iter_rows(values_only=True)):
        if absolute_idx < detection.data_start_row:
            continue
        row = list(raw_row)

        skip, reason = should_skip_row(row, col_map, skip_signal, absolute_idx)
        if skip:
            _bump_reason(skip_reasons, reason)
            continue

        rec = _build_invoice_from_row(
            row, col_map, absolute_idx, warnings, errors, skip_reasons,
        )
        if rec is not None:
            records.append(rec)

    wb.close()
    return records, company_gstin, ExtractionReport(
        records_extracted=len(records),
        rows_skipped_total=sum(skip_reasons.values()),
        skip_reasons=skip_reasons,
        warnings=warnings,
        errors=errors,
    )


def extract_pr_records_csv(file_path, detection) -> tuple:
    """Extract Invoice records from a CSV PR file (Stage 4.5)."""
    from gst_ia_core.parsers.pr_file_detector import detect_csv_encoding_and_delimiter
    encoding, delimiter = detect_csv_encoding_and_delimiter(file_path)
    raw = Path(file_path).read_bytes()
    if raw.startswith(b'\xef\xbb\xbf'):
        raw = raw[3:]
    content = raw.decode(encoding, errors='replace')

    rows_all = list(csv.reader(io.StringIO(content), delimiter=delimiter))

    company_gstin = ''
    loc = detection.company_gstin_location
    if loc:
        r = loc.get('row')
        c = loc.get('col')
        if r is not None and c is not None and r < len(rows_all):
            cells = rows_all[r]
            if c < len(cells):
                company_gstin = str(cells[c] or '').strip()

    col_map      = detection.column_map
    skip_signal  = detection.skip_row_signal
    records: List[Invoice] = []
    skip_reasons: dict = {}
    warnings: List[str] = []
    errors:   List[str] = []

    for absolute_idx, raw_row in enumerate(rows_all):
        if absolute_idx < detection.data_start_row:
            continue
        row: list = [
            (c.strip() if isinstance(c, str) and c.strip() else None) for c in raw_row
        ]

        skip, reason = should_skip_row(row, col_map, skip_signal, absolute_idx)
        if skip:
            _bump_reason(skip_reasons, reason)
            continue

        rec = _build_invoice_from_row(
            row, col_map, absolute_idx, warnings, errors, skip_reasons,
        )
        if rec is not None:
            records.append(rec)

    return records, company_gstin, ExtractionReport(
        records_extracted=len(records),
        rows_skipped_total=sum(skip_reasons.values()),
        skip_reasons=skip_reasons,
        warnings=warnings,
        errors=errors,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Stage 6 — Main entry point
# ─────────────────────────────────────────────────────────────────────────────

def parse_purchase_register(
    file_path,
    period_year: Optional[int] = None,
    period_month: Optional[int] = None,
    cache: Optional[Any] = None,
) -> dict:
    """End-to-end PR parsing pipeline.

    Returns dict:
      {
        'records':         List[Invoice],
        'company_gstin':   str,
        'anomalies':       List[dict],
        'report':          ExtractionReport,
        'format_detected': str,
        'warnings':        List[str],
      }

    Raises ValueError with a human-readable message on unrecoverable failure
    (unknown file type, empty file, detection failure, zero records).

    `period_year` and `period_month` are optional. When both are provided,
    Stage 5 record-level validation runs and populates anomalies; when either
    is missing, validation is skipped and anomalies is empty.
    """
    from gst_ia_core.parsers.pr_file_detector import detect_file_type
    from gst_ia_core.parsers.pr_format_detector import PRFormatDetector

    fp = Path(file_path)
    file_type = detect_file_type(fp)
    if file_type == 'unknown':
        raise ValueError(
            f'Unrecognised file type for {fp.name}. '
            f'Accepted formats: .xlsx, .xls, .csv, .ods'
        )

    preview = build_preview(fp, file_type)
    if not preview:
        raise ValueError(f'File {fp.name} appears to be empty.')

    detector  = PRFormatDetector(cache=cache)
    detection = detector.detect(preview)

    if file_type == 'csv':
        records, company_gstin, report = extract_pr_records_csv(fp, detection)
    else:
        records, company_gstin, report = extract_pr_records_excel(fp, detection)

    if not records:
        raise ValueError(
            f'No records extracted from {fp.name}. '
            f'Format detected: {detection.format_detected}. '
            f'Skip reasons: {report.skip_reasons}. '
            f'Errors: {report.errors[:5]}'
        )

    anomalies: List[dict] = []
    if period_year is not None and period_month is not None:
        from gst_ia_core.parsers.pr_validator import validate_pr_records
        clean_records, anomalies = validate_pr_records(
            records, period_year, period_month, company_gstin,
        )
    else:
        clean_records = records

    all_warnings: List[str] = []
    if detection.notes:
        all_warnings.append(f'Format note: {detection.notes}')
    all_warnings.extend(detection.warnings)
    all_warnings.extend(report.warnings)

    return {
        'records':         clean_records,
        'company_gstin':   company_gstin,
        'anomalies':       anomalies,
        'report':          report,
        'format_detected': detection.format_detected,
        'warnings':        all_warnings,
    }
