from __future__ import annotations

import csv
import io
import re
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from pathlib import Path
from typing import Any, Optional

_GSTIN_RE = re.compile(r'^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]$')

import openpyxl
from rapidfuzz import fuzz, process

from gst_ia_core.matching.normaliser import normalise_date, strip_bom
from gst_ia_core.models.invoice import InvoiceRecord, SupplyType
from gst_ia_core.models.request import ErrorCode
from gst_ia_core.parsers.base import BaseParser


class SourceSystem(StrEnum):
    TALLY_ERP9 = 'tally_erp9'
    TALLY_PRIME = 'tally_prime'
    BUSY = 'busy_accounting'
    ZOHO = 'zoho_books'
    QUICKBOOKS = 'quickbooks_india'
    MARG = 'marg_erp'
    MANUAL_EXCEL = 'manual_excel'
    CSV_GENERIC = 'csv_generic'


class PRParseError(ValueError):
    def __init__(self, code: ErrorCode, detail: str) -> None:
        super().__init__(detail)
        self.code = code


# ── Detection: required column sets per system (ALL must be present) ──────────

_DETECTION_COLS: dict[SourceSystem, frozenset[str]] = {
    SourceSystem.TALLY_ERP9: frozenset({'Particulars', 'Voucher No'}),
    SourceSystem.TALLY_PRIME: frozenset({'Party', 'Vch No', 'GST No'}),
    SourceSystem.BUSY: frozenset({'Party GSTIN', 'Bill No', 'Bill Date'}),
    SourceSystem.ZOHO: frozenset({'Vendor GSTIN', 'Invoice#'}),
    SourceSystem.QUICKBOOKS: frozenset({'Vendor Tax ID', 'Ref No'}),
    SourceSystem.MARG: frozenset({'GSTN No', 'Bill No'}),
}

# Detection is tried in priority order: more-specific systems first.
# MARG before BUSY so that 'Bill No' in MARG doesn't shadow BUSY detection.
_DETECTION_ORDER: list[SourceSystem] = [
    SourceSystem.TALLY_ERP9,
    SourceSystem.TALLY_PRIME,
    SourceSystem.BUSY,
    SourceSystem.ZOHO,
    SourceSystem.QUICKBOOKS,
    SourceSystem.MARG,
]

# ── Column alias maps: raw header name → standard field name ─────────────────

_COL_ALIASES: dict[SourceSystem, dict[str, str]] = {
    SourceSystem.TALLY_ERP9: {
        'Particulars': 'vendor_name',
        'Voucher No': 'invoice_number',
        'Date': 'date',
        'GSTIN of Party': 'vendor_gstin',
        'Taxable Amt': 'taxable',
        'Taxable Amount': 'taxable',
        'IGST': 'igst',
        'CGST': 'cgst',
        'SGST': 'sgst',
        'UTGST': 'sgst',
        'Cess': 'cess',
        'Total': 'total',
    },
    SourceSystem.TALLY_PRIME: {
        'Party': 'vendor_name',
        'Vch No': 'invoice_number',
        'Date': 'date',
        'GST No': 'vendor_gstin',
        'Taxable Amount': 'taxable',
        'IGST Amount': 'igst',
        'CGST Amount': 'cgst',
        'SGST Amount': 'sgst',
        'Cess Amount': 'cess',
        'Invoice Amount': 'total',
    },
    SourceSystem.BUSY: {
        'Party GSTIN': 'vendor_gstin',
        'Party Name': 'vendor_name',
        'Bill No': 'invoice_number',
        'Bill Date': 'date',
        'Taxable Amount': 'taxable',
        'IGST': 'igst',
        'CGST': 'cgst',
        'SGST': 'sgst',
        'Cess': 'cess',
        'Total': 'total',
    },
    SourceSystem.ZOHO: {
        'Vendor GSTIN': 'vendor_gstin',
        'Vendor Name': 'vendor_name',
        'Invoice#': 'invoice_number',
        'Invoice Date': 'date',
        'Taxable Amount': 'taxable',
        'IGST': 'igst',
        'CGST': 'cgst',
        'SGST': 'sgst',
        'Cess': 'cess',
        'Total': 'total',
    },
    SourceSystem.QUICKBOOKS: {
        'Vendor Tax ID': 'vendor_gstin',
        'Vendor': 'vendor_name',
        'Ref No': 'invoice_number',
        'Date': 'date',
        'Taxable Amount': 'taxable',
        'IGST': 'igst',
        'CGST': 'cgst',
        'SGST': 'sgst',
        'Cess': 'cess',
        'Total': 'total',
    },
    SourceSystem.MARG: {
        'GSTN No': 'vendor_gstin',
        'Party': 'vendor_name',
        'Bill No': 'invoice_number',
        'Bill Date': 'date',
        'Taxable Amt': 'taxable',
        'Taxable Amount': 'taxable',
        'IGST': 'igst',
        'CGST': 'cgst',
        'SGST': 'sgst',
        'Cess': 'cess',
        'Total': 'total',
    },
}

# ── Fuzzy column matching variants for Manual Excel ──────────────────────────

_FUZZY_FIELDS: dict[str, list[str]] = {
    'vendor_gstin': [
        'gstin', 'gstin/uin', 'gst/uin', 'gst number', 'gst no', 'gst no.',
        'tax id', 'supplier gst', 'vendor gst', 'supplier gstin', 'vendor gstin',
        'gstn no', 'gstin no', 'gstin no.', 'gstin of supplier', 'gstin of party',
        'party gstin', 'supplier gstin no', 'tin/gstin', 'gstin number',
        'gstin / uin', 'supplier tin', 'vendor tin',
    ],
    'invoice_number': [
        'invoice number', 'invoice no', 'invoice no.', 'invoice#', 'bill no',
        'bill no.', 'bill number', 'ref no', 'ref no.', 'voucher no', 'inv no',
        'inv. no.', 'tax invoice no', 'tax invoice number', 'invoice',
        'document number', 'document no', 'doc no', 'purchase invoice no',
        'challan no', 'purchase bill no', 'purchase no',
        'vch no', 'vch no.', 'vch number', 'voucher no.', 'voucher number',
        'vch #', 'voucher', 'reference', 'reference number', 'reference no',
    ],
    'date': [
        'date', 'invoice date', 'bill date', 'voucher date', 'inv date',
        'invoice dt', 'document date', 'doc date', 'transaction date', 'purchase date',
    ],
    'taxable': [
        'taxable value', 'taxable amount', 'taxable amt', 'taxable',
        'assessable value', 'assessable amount', 'basic amount', 'base amount',
        'taxable val',
    ],
    'igst': ['igst', 'igst amount', 'igst amt', 'integrated gst', 'integrated tax'],
    'cgst': ['cgst', 'cgst amount', 'cgst amt', 'central gst', 'central tax'],
    'sgst': ['sgst', 'sgst amount', 'sgst amt', 'state gst', 'utgst', 'state tax', 'ut tax'],
    'cess': ['cess', 'cess amount', 'cess amt', 'compensation cess'],
    'total': [
        'total', 'grand total', 'invoice amount', 'total amount', 'invoice value',
        'bill amount', 'net amount', 'total value', 'invoice total', 'gross total',
    ],
    'vendor_name': [
        'vendor name', 'supplier name', 'party name', 'party',
        'vendor', 'supplier', 'counterparty', 'creditor name', 'seller name',
        'party / supplier name', 'supplier / vendor name',
        'particulars', 'narration', 'description', 'account', 'account name',
        'ledger', 'ledger name', 'payee', 'paid to',
    ],
}


def _fuzzy_map_header(header: str) -> Optional[str]:
    """Map a raw column header to a standard field name via fuzzy matching."""
    normalized = header.strip().lower()
    best_field: Optional[str] = None
    best_score = 0
    for field, variants in _FUZZY_FIELDS.items():
        match = process.extractOne(normalized, variants, scorer=fuzz.ratio)
        if match and match[1] > best_score and match[1] >= 65:
            best_score = match[1]
            best_field = field
    return best_field


# ── Amount parsing ────────────────────────────────────────────────────────────

_CURRENCY_STRIP = re.compile(r'[₹$£€,\s]')


def _parse_amount(value: Any) -> Decimal:
    """Parse monetary values, stripping currency symbols and commas."""
    if value is None:
        return Decimal('0')
    if isinstance(value, (int, float)):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return Decimal('0')
    s = _CURRENCY_STRIP.sub('', str(value)).strip()
    if not s:
        return Decimal('0')
    try:
        return Decimal(s)
    except InvalidOperation:
        return Decimal('0')


def _str(value: Any) -> str:
    if value is None:
        return ''
    return str(value).strip()


# ── Row-skip predicates ───────────────────────────────────────────────────────

def _is_tally_total_row(row_dict: dict[str, Any]) -> bool:
    """True if this is a running-total row (invoice_number is blank)."""
    inv = _str(row_dict.get('invoice_number'))
    return not inv


def _is_busy_summary_row(row_dict: dict[str, Any]) -> bool:
    """True if this is a Busy vendor-group summary row (vendor_gstin is blank)."""
    gstin = _str(row_dict.get('vendor_gstin'))
    return not gstin


# ── Column-index builder ──────────────────────────────────────────────────────

def _build_col_index(header_row: tuple, alias_map: dict[str, str]) -> dict[str, int]:
    """Return {field_name: column_index} from a header row and alias map."""
    col_index: dict[str, int] = {}
    for i, cell in enumerate(header_row):
        if cell is None:
            continue
        key = str(cell).strip()
        field = alias_map.get(key)
        if field and field not in col_index:
            col_index[field] = i
    return col_index


def _build_fuzzy_col_index(header_row: tuple) -> dict[str, int]:
    """Build column index using fuzzy matching (for Manual Excel)."""
    col_index: dict[str, int] = {}
    for i, cell in enumerate(header_row):
        if cell is None:
            continue
        field = _fuzzy_map_header(str(cell))
        if field and field not in col_index:
            col_index[field] = i
    return col_index


def _row_dict(row: tuple, col_index: dict[str, int]) -> dict[str, Any]:
    """Extract a {field: value} dict from a data row using the col_index."""
    return {field: (row[idx] if idx < len(row) else None)
            for field, idx in col_index.items()}


def _check_required_cols(col_index: dict[str, int], file_path: Path) -> None:
    # vendor_gstin is optional — engine Pass 3 handles no-GSTIN via vendor name fallback
    required = {'invoice_number', 'date', 'taxable'}
    missing = required - col_index.keys()
    if missing:
        raise PRParseError(
            ErrorCode.PR_MISSING_REQUIRED_COLUMNS,
            f'{file_path.name}: missing required columns: {missing}. '
            f'Detected columns: {list(col_index.keys())}',
        )


# ── Split-header merging ──────────────────────────────────────────────────────

def _merge_split_header(row_a: tuple, row_b: tuple) -> tuple:
    """Combine two rows where row_b fills in blanks/continuations of row_a.
    E.g. row_a=['Taxable', 'SGST/', ...] + row_b=['Amount', 'UTGST', ...] →
         ['Taxable Amount', 'SGST/UTGST', ...].
    Only merges if row_b is mostly blank (≤40% of cells have values) —
    a purely blank-sparse row is a header continuation, not a data row.
    """
    non_blank_b = sum(1 for c in row_b if c is not None and str(c).strip())
    if non_blank_b == 0 or non_blank_b > max(1, len(row_b) * 0.4):
        return row_a  # not a continuation row
    merged: list[Any] = []
    for a, b in zip(row_a, row_b):
        a_s = str(a).strip() if a is not None else ''
        b_s = str(b).strip() if b is not None else ''
        if a_s and b_s:
            merged.append(f'{a_s} {b_s}')
        else:
            merged.append(a_s or b_s or None)
    # Pad if row_b is longer
    merged.extend(row_b[len(row_a):])
    return tuple(merged)


# ── LLM column detection ──────────────────────────────────────────────────────

_LLM_STANDARD_FIELDS = {
    'date', 'vendor_name', 'vendor_gstin', 'invoice_number',
    'taxable', 'igst', 'cgst', 'sgst', 'cess', 'total',
}

_AMOUNT_PATTERN = re.compile(r'^-?\d[\d,. ]*$')


def _cell_type_hint(cell: Any) -> str:
    """Return a type descriptor for LLM context. Never returns actual amounts."""
    if cell is None:
        return ''
    if hasattr(cell, 'strftime'):
        return '<date>'
    s = str(cell).strip()
    if not s:
        return ''
    if _AMOUNT_PATTERN.match(s.replace(',', '').replace(' ', '')):
        return '<number>'
    return s[:60]  # safe: text cells like column headers


def _call_llm_column_detection(
    sheet_previews: dict[str, list[tuple]],
) -> Optional[tuple[str, int, dict[str, int]]]:
    """Ask Gemini to identify header row and column→field mappings.

    Only column headers and type hints (no actual amounts) are sent.
    Returns (sheet_name, header_row_idx, col_index) or None on failure.
    """
    import json as _json
    import os
    api_key = os.environ.get('GSTIA_GOOGLE_API_KEY') or os.environ.get('GOOGLE_API_KEY')
    if not api_key:
        return None
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError:
        return None

    sheet_blocks: list[str] = []
    for sname, rows in sheet_previews.items():
        lines = [f'Sheet "{sname}":']
        for row_idx, row in enumerate(rows[:15]):
            hints = [_cell_type_hint(c) for c in row]
            non_empty = [h for h in hints if h]
            if not non_empty:
                continue
            lines.append(f'  row {row_idx}: {hints}')
        if len(lines) > 1:
            sheet_blocks.append('\n'.join(lines))

    if not sheet_blocks:
        return None

    prompt = (
        'You are mapping an Indian purchase register (purchase book / voucher register) '
        'Excel file to standard GST fields.\n\n'
        'Below are the first rows of each sheet. '
        '<number> means a numeric/amount cell. <date> means a date cell. '
        'Text cells show their actual header text.\n\n'
        + '\n\n'.join(sheet_blocks)
        + '\n\n'
        'Respond with JSON ONLY — no prose:\n'
        '{\n'
        '  "sheet_name": "<sheet with purchase data>",\n'
        '  "header_row": <0-based index of main header row>,\n'
        '  "data_start_row": <0-based index of first data row>,\n'
        '  "column_map": { "<col_idx>": "<field>" }\n'
        '}\n'
        'Valid fields: date, vendor_name, vendor_gstin, invoice_number, '
        'taxable, igst, cgst, sgst, cess, total.\n'
        'Omit vendor_gstin if no GSTIN column exists.\n'
        'Use the first of duplicate column names (e.g. two "Tax Amount" cols — pick the first).'
    )

    try:
        client = ChatGoogleGenerativeAI(model='gemini-2.5-flash-lite', google_api_key=api_key)
        response = client.invoke([{'role': 'user', 'content': prompt}])
        text = getattr(response, 'content', str(response)).strip()
        if text.startswith('```'):
            text = '\n'.join(text.split('\n')[1:])
            text = text.rsplit('```', 1)[0].strip()
        data = _json.loads(text)
        sname = data.get('sheet_name') or next(iter(sheet_previews))
        header_row = int(data.get('header_row', 0))
        col_map_raw: dict[str, str] = data.get('column_map') or {}
        col_index: dict[str, int] = {}
        for k, v in col_map_raw.items():
            if v in _LLM_STANDARD_FIELDS:
                col_index[v] = int(k)
        if col_index:
            return sname, header_row, col_index
    except Exception:
        pass
    return None


# ── Main parser ───────────────────────────────────────────────────────────────


class PRParser(BaseParser):
    """Parse purchase registers from any source system.

    Detection order (all sheets scanned):
      1. Known ERP exact match (Tally/Busy/Zoho/QB/Marg)
      2. Fuzzy: GSTIN + Invoice No
      3. Fuzzy: GSTIN + Date
      4. Fuzzy with split-header merge: Invoice No + Date (no GSTIN required)
      5. GSTIN data scan: find GSTIN values in cells → row above is header
      6. LLM fallback: Claude haiku maps arbitrary headers (numbers never sent)
    """

    def __init__(self, tenant_id: str, job_id: str) -> None:
        self._tenant_id = tenant_id
        self._job_id = job_id
        self._row_counter = 0

    def parse(self, file_path: Path) -> list[InvoiceRecord]:
        self._row_counter = 0
        fp = Path(file_path)
        suffix = fp.suffix.lower()
        if suffix == '.csv':
            return self._parse_csv(fp)
        elif suffix in ('.xlsx', '.xls'):
            system, sheet_name, header_row_idx, header_row, llm_col_index = self._detect_system(fp)
            return self._parse_excel(fp, system, sheet_name, header_row_idx, header_row, llm_col_index)
        else:
            raise PRParseError(
                ErrorCode.PR_FORMAT_UNRECOGNISED,
                f'Unsupported file extension: {suffix}',
            )

    def detect_source_system(self, file_path: Path) -> SourceSystem:
        """Public: return the detected SourceSystem for a given file."""
        fp = Path(file_path)
        if fp.suffix.lower() == '.csv':
            return SourceSystem.CSV_GENERIC
        system, _, _, _, _ = self._detect_system(fp)
        return system

    # ── Excel detection (all sheets, split-header aware, LLM fallback) ────────

    def _detect_system(
        self, file_path: Path
    ) -> tuple[SourceSystem, str, int, tuple, Optional[dict[str, int]]]:
        """Scan ALL sheets and all detection strategies.

        Returns (system, sheet_name, header_row_idx, header_row, llm_col_index).
        llm_col_index is non-None only when the LLM was used; callers must
        prefer it over building col_index from header_row.
        """
        try:
            wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        except Exception as exc:
            raise PRParseError(ErrorCode.PR_FORMAT_UNRECOGNISED, str(exc)) from exc

        active_name = (wb.active.title if wb.active is not None
                       else (wb.sheetnames[0] if wb.sheetnames else ''))
        ordered = [active_name] + [s for s in wb.sheetnames if s != active_name]

        sheet_data: dict[str, list[tuple]] = {}
        for sname in ordered:
            try:
                rows: list[tuple] = []
                for i, row in enumerate(wb[sname].iter_rows(values_only=True)):
                    rows.append(row)
                    if i >= 49:
                        break
                sheet_data[sname] = rows
            except Exception:
                sheet_data[sname] = []
        wb.close()

        # Build augmented row set: originals + split-header merged pairs
        def _candidate_rows(sname: str) -> list[tuple[int, tuple, bool]]:
            """Yield (row_idx, row, is_merged) candidates for a sheet."""
            rows = sheet_data[sname]
            candidates = [(i, r, False) for i, r in enumerate(rows)]
            for i in range(len(rows) - 1):
                merged = _merge_split_header(rows[i], rows[i + 1])
                if merged is not rows[i]:  # merging happened
                    candidates.append((i, merged, True))
            return candidates

        # ── 1. Known ERP exact match ──────────────────────────────────────────
        for system in _DETECTION_ORDER:
            required = _DETECTION_COLS[system]
            for sname in ordered:
                for row_idx, row, _ in _candidate_rows(sname):
                    header_set = {str(c).strip() for c in row if c is not None}
                    if required <= header_set:
                        return system, sname, row_idx, row, None

        # ── 2. Fuzzy: GSTIN + invoice_number ─────────────────────────────────
        for sname in ordered:
            for row_idx, row, _ in _candidate_rows(sname):
                ci = _build_fuzzy_col_index(row)
                if 'vendor_gstin' in ci and 'invoice_number' in ci:
                    return SourceSystem.MANUAL_EXCEL, sname, row_idx, row, None

        # ── 3. Fuzzy: GSTIN + date ────────────────────────────────────────────
        for sname in ordered:
            for row_idx, row, _ in _candidate_rows(sname):
                ci = _build_fuzzy_col_index(row)
                if 'vendor_gstin' in ci and 'date' in ci:
                    return SourceSystem.MANUAL_EXCEL, sname, row_idx, row, None

        # ── 4. Fuzzy no-GSTIN: invoice_number + date (Tally voucher registers)
        for sname in ordered:
            for row_idx, row, _ in _candidate_rows(sname):
                ci = _build_fuzzy_col_index(row)
                if 'invoice_number' in ci and 'date' in ci and ('taxable' in ci or 'total' in ci):
                    return SourceSystem.MANUAL_EXCEL, sname, row_idx, row, None

        # ── 5. GSTIN data scan: row above a GSTIN-containing row ──────────────
        for sname in ordered:
            rows = sheet_data[sname]
            for row_idx in range(1, len(rows)):
                for cell in rows[row_idx]:
                    if cell and _GSTIN_RE.match(str(cell).strip().upper()):
                        header_row = rows[row_idx - 1]
                        ci = _build_fuzzy_col_index(header_row)
                        if ci:
                            return SourceSystem.MANUAL_EXCEL, sname, row_idx - 1, header_row, None
                        break

        # ── 6. LLM fallback (column headers + type hints only, no amounts) ────
        llm_result = _call_llm_column_detection(sheet_data)
        if llm_result is not None:
            llm_sname, llm_header_row, llm_col_index = llm_result
            return SourceSystem.MANUAL_EXCEL, llm_sname, llm_header_row, (), llm_col_index

        # ── Failed: build helpful error ───────────────────────────────────────
        all_sheet_info = []
        for sname in ordered:
            for row in sheet_data[sname]:
                cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
                if len(cells) >= 3:
                    all_sheet_info.append(f'{sname}: {cells[:8]}')
                    break

        raise PRParseError(
            ErrorCode.PR_FORMAT_UNRECOGNISED,
            f'Cannot detect source system in {file_path.name}. '
            f'Sheets: {list(ordered)}. Headers: {all_sheet_info or "none"}. '
            f'Add an "Invoice No" and "Date" column to the purchase register.',
        )

    # ── Excel parsing ─────────────────────────────────────────────────────────

    def _parse_excel(
        self,
        file_path: Path,
        system: SourceSystem,
        sheet_name: str,
        header_row_idx: int,
        header_row: tuple,
        llm_col_index: Optional[dict[str, int]],
    ) -> list[InvoiceRecord]:
        if llm_col_index is not None:
            col_index = llm_col_index
        elif system == SourceSystem.MANUAL_EXCEL:
            col_index = _build_fuzzy_col_index(header_row)
        else:
            col_index = _build_col_index(header_row, _COL_ALIASES[system])

        _check_required_cols(col_index, file_path)

        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        ws = wb[sheet_name]
        records: list[InvoiceRecord] = []

        for absolute_idx, row in enumerate(ws.iter_rows(values_only=True)):
            if absolute_idx <= header_row_idx:
                continue  # skip title/header rows
            rd = _row_dict(row, col_index)

            # System-specific row-skip logic
            if system in (SourceSystem.TALLY_ERP9, SourceSystem.TALLY_PRIME) and _is_tally_total_row(rd):
                continue
            if system == SourceSystem.BUSY and _is_busy_summary_row(rd):
                continue

            # Skip summary/total rows: blank invoice_number + non-blank vendor_name saying "Total"
            vendor_name_val = _str(rd.get('vendor_name', ''))
            inv_num_val = _str(rd.get('invoice_number', ''))
            if not inv_num_val and 'total' in vendor_name_val.lower():
                continue

            # Skip blank rows
            if all(v is None for v in rd.values()):
                continue

            rec = self._build_record_from_dict(rd, file_path)
            if rec is not None:
                records.append(rec)

        wb.close()
        return records

    # ── CSV parsing ───────────────────────────────────────────────────────────

    def _parse_csv(self, file_path: Path) -> list[InvoiceRecord]:
        raw = file_path.read_bytes()
        content = strip_bom(raw).decode('utf-8-sig', errors='replace')

        reader = csv.DictReader(io.StringIO(content))

        # Normalize fieldnames: CSV may have exact or fuzzy headers
        if reader.fieldnames is None:
            raise PRParseError(ErrorCode.PR_FORMAT_UNRECOGNISED,
                               f'{file_path}: empty CSV')

        # Build a field-name → standard field map
        field_map: dict[str, str] = {}
        for raw_name in reader.fieldnames:
            if raw_name is None:
                continue
            # Try exact alias (csv_generic has snake_case names)
            _exact: dict[str, str] = {
                'vendor_gstin': 'vendor_gstin',
                'invoice_number': 'invoice_number',
                'invoice_date': 'date',
                'taxable_value': 'taxable',
                'igst': 'igst',
                'cgst': 'cgst',
                'sgst': 'sgst',
                'cess': 'cess',
                'total': 'total',
                'vendor_name': 'vendor_name',
            }
            field = _exact.get(raw_name.strip().lower())
            if field is None:
                field = _fuzzy_map_header(raw_name)
            if field:
                field_map[raw_name] = field

        records: list[InvoiceRecord] = []
        for row in reader:
            rd = {field_map[k]: v for k, v in row.items() if k in field_map}
            if not rd.get('vendor_gstin') or not rd.get('invoice_number'):
                continue
            rec = self._build_record_from_dict(rd, file_path)
            if rec is not None:
                records.append(rec)
        return records

    # ── Record builder ────────────────────────────────────────────────────────

    def _build_record_from_dict(
        self, rd: dict[str, Any], file_path: Path
    ) -> Optional[InvoiceRecord]:
        gstin = _str(rd.get('vendor_gstin'))
        inv_num = _str(rd.get('invoice_number'))
        if not gstin or not inv_num:
            return None

        date_raw = rd.get('date')
        invoice_date = normalise_date(date_raw)
        if invoice_date is None:
            return None  # skip rows with unparseable dates

        taxable = _parse_amount(rd.get('taxable'))
        igst = _parse_amount(rd.get('igst'))
        cgst = _parse_amount(rd.get('cgst'))
        sgst = _parse_amount(rd.get('sgst'))
        cess = _parse_amount(rd.get('cess'))
        total_tax = igst + cgst + sgst + cess
        total_value = taxable + total_tax

        # Infer supply type from tax components
        if igst > Decimal('0'):
            supply_type = SupplyType.B2B  # inter-state
        else:
            supply_type = SupplyType.B2B  # intra-state still B2B from PR perspective

        # Infer GST rate from taxable + total_tax
        if taxable > Decimal('0') and total_tax > Decimal('0'):
            gst_rate = (total_tax / taxable * 100).quantize(Decimal('0.01'))
        else:
            gst_rate = Decimal('0')

        self._row_counter += 1
        rk = f'raw:{self._tenant_id}:{self._job_id}:PR:{self._row_counter}'

        vendor_name = _str(rd.get('vendor_name')) or None
        return InvoiceRecord(
            source='purchase_register',
            vendor_gstin=gstin,
            invoice_number=inv_num,
            invoice_date=invoice_date,
            supply_type=supply_type,
            taxable_value=taxable,
            igst=igst,
            cgst=cgst,
            sgst=sgst,
            cess=cess,
            total_tax=total_tax,
            total_value=total_value,
            gst_rate=gst_rate,
            itc_available=True,
            itc_eligible_amount=total_tax,
            is_reverse_charge=False,
            vendor_name=vendor_name,
            raw_source_key=rk,
        )
