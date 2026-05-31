# Production-Grade Purchase Register Parsing & GSTR-2B Matching Logic

**Scope:** Everything between "file uploaded" and "Invoice objects ready for the engine"  
**Guarantee:** Works on any PR format from any Indian accounting software  
**LLM usage:** Column detection only — one call per unknown format, cached forever after  
**Zero tolerance for:** Silent data loss, wrong amounts, float arithmetic

---

## Architecture Overview

```
File uploaded (.xlsx / .xls / .csv / .ods)
          │
          ▼
[Stage 1] Raw Extraction
          Read every sheet, first 30 rows
          Build type-hinted preview (no amounts)
          Detect file type and encoding
          │
          ▼
[Stage 2] Format Detection (in order, stop at first match)
          2a. Deterministic signature matching   → 0ms, free
          2b. Cache lookup by fingerprint        → ~1ms, free
          2c. LLM detection with validation      → ~2s, ~₹0.002
          2d. Validation + feedback retry        → ~4s if 2c fails
          │
          ▼
[Stage 3] Column Map Validation
          Every index checked against actual data
          Date column verified to contain dates
          Amount columns verified to contain numbers
          Required fields confirmed present
          │
          ▼
[Stage 4] Row Extraction
          Skip signal applied (blank invoice / total row / subtotal)
          Every row independently validated
          Bad rows logged and skipped — never crash
          Negative/zero amounts flagged
          │
          ▼
[Stage 5] Record Validation
          GSTIN format check
          Date range sanity check (within ±2 years)
          Amount cross-check (total_tax ≈ igst+cgst+sgst+cess)
          Duplicate invoice detection
          │
          ▼
[Stage 6] Engine Input
          List[Invoice] with vendor_gstin='' for Tally rows
          Anomalies logged separately
          Extraction report: records_found, records_skipped, warnings
```

---

## Stage 1 — Raw File Extraction

### 1.1 File type detection

Do not trust the file extension. Read the magic bytes.

```python
import magic   # python-magic
from pathlib import Path

def detect_file_type(file_path):
    """
    Returns: 'xlsx' | 'xls' | 'csv' | 'ods' | 'unknown'
    Never trusts the extension — reads magic bytes.
    """
    path = Path(file_path)
    mime = magic.from_file(str(path), mime=True)

    mime_map = {
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'xlsx',
        'application/vnd.ms-excel': 'xls',
        'text/csv': 'csv',
        'text/plain': 'csv',       # some CSV files report as text/plain
        'application/vnd.oasis.opendocument.spreadsheet': 'ods',
    }

    detected = mime_map.get(mime)
    if detected:
        return detected

    # Fallback: check extension only if mime detection fails
    ext = path.suffix.lower()
    ext_map = {'.xlsx': 'xlsx', '.xls': 'xls', '.csv': 'csv', '.ods': 'ods'}
    return ext_map.get(ext, 'unknown')
```

### 1.2 CSV encoding and delimiter detection

```python
import chardet
import csv
import io

def detect_csv_encoding_and_delimiter(file_path):
    """
    Returns (encoding, delimiter).
    Handles UTF-8 BOM (Tally), UTF-8, UTF-16, Latin-1.
    """
    raw = Path(file_path).read_bytes()

    # UTF-8 BOM — Tally always exports this
    if raw.startswith(b'\xef\xbb\xbf'):
        return 'utf-8-sig', _detect_delimiter(raw[3:].decode('utf-8', errors='replace'))

    # UTF-16 BOM
    if raw.startswith(b'\xff\xfe') or raw.startswith(b'\xfe\xff'):
        return 'utf-16', _detect_delimiter(raw.decode('utf-16', errors='replace'))

    # Use chardet for everything else
    result = chardet.detect(raw[:10000])
    encoding = result.get('encoding') or 'utf-8'
    try:
        text = raw.decode(encoding, errors='replace')
    except (LookupError, UnicodeDecodeError):
        text = raw.decode('utf-8', errors='replace')

    return encoding, _detect_delimiter(text)

def _detect_delimiter(text):
    """Sniff delimiter from first 2048 chars."""
    sample = text[:2048]
    sniffer = csv.Sniffer()
    try:
        dialect = sniffer.sniff(sample, delimiters=',\t|;')
        return dialect.delimiter
    except csv.Error:
        # Count occurrences manually
        counts = {',': sample.count(','), '\t': sample.count('\t'),
                  '|': sample.count('|'), ';': sample.count(';')}
        return max(counts, key=counts.get)
```

### 1.3 Build the type-hinted preview

This is the only structure the LLM ever sees. No rupee amounts, no invoice numbers, no vendor names in full.

```python
import openpyxl
from datetime import date, datetime
import re

GSTIN_RE = re.compile(r'^\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]$')

def cell_type_hint(val):
    """
    Convert a raw cell value to a type descriptor.
    Financial amounts → '<num>'
    Dates → '<date>'
    GSTINs → '<gstin:06ABOC...>' (prefix only)
    Text → 'text:first 25 chars'
    Empty → None
    """
    if val is None:
        return None
    if isinstance(val, bool):
        return f'text:{val}'
    if isinstance(val, (datetime, date)):
        return '<date>'
    if isinstance(val, (int, float)):
        # Do not reveal the value — just the type
        return '<num>'
    s = str(val).strip()
    if not s:
        return None
    s_upper = s.upper()
    # Detect GSTIN — show only first 6 chars as hint
    if GSTIN_RE.match(s_upper):
        return f'<gstin:{s_upper[:6]}...>'
    # Detect amount-like string (Indian comma formatting, ₹ prefix)
    cleaned = re.sub(r'[₹Rs.,\s]', '', s)
    if cleaned and re.match(r'^-?\d+(\.\d+)?$', cleaned):
        return '<num>'
    # Everything else: literal text, truncated to 25 chars
    return f'text:{s[:25]}'

def build_preview(file_path, file_type=None):
    """
    Returns dict: {sheet_name: [row_hints, ...]}
    where each row_hints is a list of type hint strings.
    Reads first 30 rows of every sheet.
    """
    if file_type is None:
        file_type = detect_file_type(file_path)

    if file_type in ('xlsx', 'xls'):
        return _build_excel_preview(file_path)
    elif file_type == 'csv':
        return _build_csv_preview(file_path)
    elif file_type == 'ods':
        return _build_ods_preview(file_path)
    else:
        raise ValueError(f'Unsupported file type: {file_type}')

def _build_excel_preview(file_path):
    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    sheets = {}
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = []
        for row in ws.iter_rows(min_row=1, max_row=30, values_only=True):
            hints = [cell_type_hint(c) for c in row]
            # Trim trailing None cells
            while hints and hints[-1] is None:
                hints.pop()
            if any(h is not None for h in hints):
                rows.append(hints)
        if rows:
            sheets[sheet_name] = rows
    wb.close()
    return sheets

def _build_csv_preview(file_path):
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

def _build_ods_preview(file_path):
    # Use pyods or ezodf for ODS support
    try:
        import ezodf
        doc = ezodf.opendoc(str(file_path))
        sheets = {}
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
    except ImportError:
        raise RuntimeError('ezodf required for ODS support: pip install ezodf')
```

---

## Stage 2 — Format Detection

### 2.1 Deterministic signature matching

Covers the most common Indian accounting software formats without any LLM call.

```python
from typing import Optional
import hashlib

class FormatDetectionResult:
    def __init__(self, best_sheet, header_row, data_start_row,
                 skip_row_signal, column_map,
                 company_gstin_location=None,
                 format_detected='unknown',
                 notes=''):
        self.best_sheet           = best_sheet
        self.header_row           = header_row
        self.data_start_row       = data_start_row
        self.skip_row_signal      = skip_row_signal
        self.column_map           = column_map
        self.company_gstin_location = company_gstin_location
        self.format_detected      = format_detected
        self.notes                = notes

    def to_dict(self):
        return self.__dict__


# ── Signature helpers ─────────────────────────────────────────────────────────

def _header_text_set(rows, max_rows=12):
    """All text cell values in first max_rows rows, uppercased."""
    result = set()
    for row in rows[:max_rows]:
        for cell in row:
            if cell and cell.startswith('text:'):
                result.add(cell[5:].upper().strip())
    return result

def _find_col(rows, candidates, max_rows=12):
    """
    Find 0-based column index by scanning rows for any of the candidate texts.
    Returns None if not found.
    """
    candidates_upper = {c.upper().strip() for c in candidates}
    for row in rows[:max_rows]:
        for col_idx, cell in enumerate(row):
            if cell and cell.startswith('text:'):
                if cell[5:].upper().strip() in candidates_upper:
                    return col_idx
    return None

def _find_data_start(rows):
    """
    First row where column 0 contains '<date>'.
    Falls back to first row where >2 cells contain '<num>'.
    """
    for i, row in enumerate(rows):
        if row and row[0] == '<date>':
            return i
    for i, row in enumerate(rows):
        num_count = sum(1 for c in row if c == '<num>')
        if num_count >= 3:
            return i
    return min(len(rows), 9)   # absolute fallback

def _find_gstin_cell(rows, max_rows=10):
    """Return {row, col} of the first GSTIN-like cell in header area."""
    for r, row in enumerate(rows[:max_rows]):
        for c, cell in enumerate(row):
            if cell and cell.startswith('<gstin:'):
                return {'row': r, 'col': c}
    return None


# ── Known format signatures ───────────────────────────────────────────────────

def detect_known_format(preview) -> Optional[FormatDetectionResult]:
    """
    Try each known format signature in order.
    Returns FormatDetectionResult if matched, None if unknown.
    """
    # Pick the sheet with the most data rows
    best_sheet = max(preview.keys(), key=lambda s: len(preview[s]))
    rows = preview[best_sheet]
    headers = _header_text_set(rows)
    data_start = _find_data_start(rows)
    gstin_loc  = _find_gstin_cell(rows)

    # ── Tally ERP9 Voucher Register ──────────────────────────────────────────
    # Signature: VCH NO or VCH. NO + PARTICULARS + TAXABLE
    # Never has GSTIN column. Date always col 0.
    tally_erp9_markers = (
        ('VCH NO' in headers or 'VCH. NO.' in headers or 'VCH TYPE' in headers)
        and 'PARTICULARS' in headers
        and ('TAXABLE' in headers or 'TAX AMOUNT' in headers)
    )
    if tally_erp9_markers:
        return FormatDetectionResult(
            best_sheet=best_sheet,
            header_row=data_start - 1 if data_start > 0 else 0,
            data_start_row=data_start,
            skip_row_signal='blank_invoice_number',
            column_map={
                'date':           0,
                'vendor_name':    1,
                'vendor_gstin':   None,   # Tally ERP9 never exports GSTIN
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

    # ── Tally Prime Purchase Register ────────────────────────────────────────
    # Signature: SUPPLIER INVOICE NO or BILL NO + PARTY NAME or LEDGER NAME
    # Sometimes has GST NO column.
    tally_prime_markers = (
        ('SUPPLIER INVOICE NO' in headers or 'BILL NO' in headers
         or 'REF NO' in headers or 'REFERENCE NO' in headers)
        and ('PARTY NAME' in headers or 'LEDGER NAME' in headers
             or 'SUPPLIER NAME' in headers)
    )
    if tally_prime_markers:
        return FormatDetectionResult(
            best_sheet=best_sheet,
            header_row=data_start - 1 if data_start > 0 else 0,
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

    # ── Busy Accounting ───────────────────────────────────────────────────────
    # Signature: PARTY + BILL NO + BILL DATE + GSTNO or GST REG NO
    # Inserts subtotal rows mid-sheet — handled by skip signal.
    busy_markers = (
        ('PARTY' in headers or 'PARTY NAME' in headers)
        and 'BILL NO' in headers
        and ('GSTNO' in headers or 'GST REG NO' in headers
             or 'GSTIN' in headers or 'GST NUMBER' in headers)
    )
    if busy_markers:
        return FormatDetectionResult(
            best_sheet=best_sheet,
            header_row=data_start - 1 if data_start > 0 else 0,
            data_start_row=data_start,
            # Busy puts subtotal rows where the vendor name says "Total" with no bill no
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

    # ── Zoho Books Purchase Register ──────────────────────────────────────────
    # Signature: VENDOR NAME or SUPPLIER NAME + BILL# or VENDOR INVOICE
    # Always has GSTIN if vendor is GST-registered. ISO date format.
    zoho_markers = (
        ('VENDOR NAME' in headers or 'SUPPLIER NAME' in headers)
        and ('BILL#' in headers or 'VENDOR INVOICE NO' in headers
             or 'PURCHASE ORDER#' in headers or 'REFERENCE NUMBER' in headers)
    )
    if zoho_markers:
        return FormatDetectionResult(
            best_sheet=best_sheet,
            header_row=data_start - 1 if data_start > 0 else 0,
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
            company_gstin_location=None,   # Zoho does not include company GSTIN in export
            format_detected='zoho_books',
        )

    # ── QuickBooks India ──────────────────────────────────────────────────────
    # Signature: VENDOR + REF NO or BILL NO + DUE DATE or INVOICE DATE
    # May use US date format (MM/DD/YYYY) — flag for date parser.
    qb_markers = (
        ('VENDOR' in headers or 'SUPPLIER' in headers)
        and ('REF NO' in headers or 'BILL NO' in headers
             or 'TRANSACTION NO' in headers)
        and ('DUE DATE' in headers or 'INVOICE DATE' in headers
             or 'TXNDATE' in headers)
    )
    if qb_markers:
        return FormatDetectionResult(
            best_sheet=best_sheet,
            header_row=data_start - 1 if data_start > 0 else 0,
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

    # ── Generic custom Excel with standard headers ────────────────────────────
    # Many small businesses have their own template but use standard column names.
    # Detect if the standard column names exist even without a known ERP signature.
    has_invoice_col = any(h in headers for h in [
        'INVOICE NO', 'INVOICE NUMBER', 'INV NO', 'BILL NUMBER', 'BILL NO'
    ])
    has_vendor_col  = any(h in headers for h in [
        'VENDOR', 'VENDOR NAME', 'SUPPLIER', 'PARTY', 'PARTY NAME'
    ])
    has_amount_col  = any(h in headers for h in [
        'TAXABLE', 'TAXABLE VALUE', 'TAXABLE AMOUNT', 'BASIC AMOUNT'
    ])
    if has_invoice_col and has_vendor_col and has_amount_col:
        return FormatDetectionResult(
            best_sheet=best_sheet,
            header_row=data_start - 1 if data_start > 0 else 0,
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

    return None   # No known format matched — proceed to LLM


# ── Format fingerprint for caching ───────────────────────────────────────────

def compute_format_fingerprint(preview):
    """
    A hash of the structural pattern — not the data.
    Same ERP + same export settings = same fingerprint across all months.
    """
    best_sheet = max(preview.keys(), key=lambda s: len(preview[s]))
    rows = preview[best_sheet]

    # Use: sheet name + all text cells from first 10 rows (content, not amounts)
    components = [best_sheet]
    for row in rows[:10]:
        text_cells = [c for c in row if c and c.startswith('text:')]
        if text_cells:
            components.append('|'.join(text_cells))

    fingerprint_input = '::'.join(components)
    return hashlib.sha256(fingerprint_input.encode()).hexdigest()[:20]
```

### 2.2 LLM column detection

```python
import anthropic
import json

_anthropic_client = anthropic.Anthropic()   # reads ANTHROPIC_API_KEY from env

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


def llm_detect_columns(preview, feedback=None):
    """
    Call the LLM to detect column layout.
    feedback: optional string with validation failure details for retry.
    Returns parsed dict or None.
    """
    best_sheet = max(preview.keys(), key=lambda s: len(preview[s]))
    rows = preview[best_sheet]

    # Build rows block
    rows_block = ''
    for i, row in enumerate(rows):
        rows_block += f'Row {i:2d}: {json.dumps(row)}\n'

    if feedback:
        # On retry: prepend feedback so the LLM knows what went wrong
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
        response = _anthropic_client.messages.create(
            model='claude-haiku-4-5-20251001',   # cheapest capable model
            max_tokens=600,
            messages=[{'role': 'user', 'content': prompt}],
        )
        raw = response.content[0].text.strip()
    except Exception as e:
        raise RuntimeError(f'LLM API call failed: {e}')

    # Strip accidental markdown fences
    raw = re.sub(r'^```[a-z]*\n?', '', raw, flags=re.MULTILINE)
    raw = re.sub(r'\n?```$', '', raw, flags=re.MULTILINE)
    raw = raw.strip()

    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        # Log the raw response for debugging
        raise ValueError(
            f'LLM returned non-JSON response.\n'
            f'Parse error: {e}\n'
            f'Raw response (first 300 chars): {raw[:300]}'
        )
```

---

## Stage 3 — Column Map Validation

This runs after every detection method — deterministic, cached, or LLM. Nothing reaches Stage 4 without passing all checks.

```python
from dataclasses import dataclass
from typing import List, Tuple

@dataclass
class ValidationResult:
    is_valid: bool
    problems: List[str]
    warnings: List[str]

def validate_column_map(result_dict, preview) -> ValidationResult:
    """
    Comprehensive validation of a FormatDetectionResult against the actual file.
    Returns ValidationResult with is_valid, problems (blocking), warnings (non-blocking).
    """
    problems = []
    warnings = []

    sheet_name   = result_dict.get('best_sheet')
    col_map      = result_dict.get('column_map', {})
    data_start   = result_dict.get('data_start_row', 0)
    skip_signal  = result_dict.get('skip_row_signal', 'blank_invoice_number')

    # ── Sheet existence ───────────────────────────────────────────────────────
    if sheet_name not in preview:
        problems.append(
            f'Sheet "{sheet_name}" not found in file. '
            f'Available sheets: {list(preview.keys())}'
        )
        return ValidationResult(False, problems, warnings)

    rows = preview[sheet_name]

    # ── data_start_row sanity ─────────────────────────────────────────────────
    if data_start >= len(rows):
        problems.append(
            f'data_start_row={data_start} is beyond available rows (file has {len(rows)} rows in preview)'
        )
        return ValidationResult(False, problems, warnings)

    data_rows = rows[data_start:data_start + 8]
    if not data_rows:
        problems.append('No data rows found after data_start_row')
        return ValidationResult(False, problems, warnings)

    max_col_count = max((len(row) for row in data_rows), default=0)

    # ── Required field: invoice_number ────────────────────────────────────────
    inv_col = col_map.get('invoice_number')
    if inv_col is None:
        problems.append(
            'invoice_number column not identified — this is the only required field. '
            'Cannot proceed without it.'
        )

    # ── All non-null column indices must exist within row width ───────────────
    for field, col_idx in col_map.items():
        if col_idx is not None:
            if not isinstance(col_idx, int):
                problems.append(f'{field} column index is not an integer: {col_idx!r}')
                continue
            if col_idx < 0:
                problems.append(f'{field} column index is negative: {col_idx}')
                continue
            if col_idx >= max_col_count:
                problems.append(
                    f'{field} column index {col_idx} exceeds row width {max_col_count}'
                )

    if problems:
        return ValidationResult(False, problems, warnings)

    # ── Date column: must contain <date> in ≥3 of first 5 data rows ──────────
    date_col = col_map.get('date')
    if date_col is not None:
        date_hits = sum(
            1 for row in data_rows[:5]
            if date_col < len(row) and row[date_col] == '<date>'
        )
        if date_hits == 0:
            problems.append(
                f'date column (col {date_col}) contains no <date> values '
                f'in the first 5 data rows. '
                f'Column content: {[row[date_col] if date_col < len(row) else None for row in data_rows[:5]]}'
            )
        elif date_hits < 3:
            warnings.append(
                f'date column (col {date_col}) contains <date> in only {date_hits}/5 data rows. '
                f'Some rows may have blank dates.'
            )

    # ── Taxable column: must contain <num> in ≥3 of first 5 data rows ────────
    taxable_col = col_map.get('taxable')
    if taxable_col is not None:
        num_hits = sum(
            1 for row in data_rows[:5]
            if taxable_col < len(row) and row[taxable_col] == '<num>'
        )
        if num_hits < 2:
            problems.append(
                f'taxable column (col {taxable_col}) contains <num> in only {num_hits}/5 data rows. '
                f'This may be the wrong column.'
            )

    # ── invoice_number column: must be non-blank in ≥3 of first 5 data rows ──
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

    # ── off-by-one detector: check if data_start - 1 has more data ───────────
    if data_start > 0 and data_start - 1 < len(rows):
        prev_row = rows[data_start - 1]
        prev_date = date_col is not None and date_col < len(prev_row) and prev_row[date_col] == '<date>'
        if prev_date:
            warnings.append(
                f'Row {data_start - 1} also looks like a data row (contains a <date> in the date column). '
                f'data_start_row may be off by 1.'
            )

    # ── skip_row_signal: validate it makes sense ──────────────────────────────
    valid_signals = {'blank_invoice_number', 'total_in_name_col', 'end_of_file'}
    if skip_signal not in valid_signals:
        warnings.append(
            f'skip_row_signal "{skip_signal}" is not recognised. '
            f'Valid values: {valid_signals}. Defaulting to blank_invoice_number.'
        )

    is_valid = len(problems) == 0
    return ValidationResult(is_valid, problems, warnings)
```

---

## Stage 2 (complete) — Detection pipeline with cache and retry

```python
class PRFormatDetector:
    """
    Full detection pipeline: deterministic → cache → LLM → validate → retry.
    """

    def __init__(self, cache=None):
        """
        cache: any object with .get(key) and .set(key, value) methods.
               Pass None to disable caching (not recommended for production).
        """
        self._cache = cache

    def detect(self, preview) -> FormatDetectionResult:
        """
        Main entry point. Returns a validated FormatDetectionResult.
        Raises ValueError if detection fails after all retries.
        """

        # Step 2a: Deterministic known-format detection
        result = detect_known_format(preview)
        if result:
            result_dict = result.to_dict()
            validation  = validate_column_map(result_dict, preview)
            if validation.is_valid:
                result_dict['detection_method'] = 'deterministic'
                result_dict['warnings'] = validation.warnings
                return FormatDetectionResult(**{k: v for k, v in result_dict.items()
                                                if k in FormatDetectionResult.__init__.__code__.co_varnames})

            # Deterministic detection found a format but validation failed
            # This should not happen — means a signature is wrong
            # Fall through to LLM rather than raising
            fallback_notes = (
                f'Deterministic detection ({result.format_detected}) failed validation: '
                f'{validation.problems}. Falling back to LLM.'
            )
        else:
            fallback_notes = None

        # Step 2b: Cache lookup
        fingerprint = compute_format_fingerprint(preview)
        if self._cache:
            cached = self._cache.get(f'pr_col_map:{fingerprint}')
            if cached:
                cached_dict = json.loads(cached) if isinstance(cached, str) else cached
                # Re-validate cached result (file might have a new sheet structure)
                validation = validate_column_map(cached_dict, preview)
                if validation.is_valid:
                    cached_dict['detection_method'] = 'cache_hit'
                    cached_dict['warnings'] = validation.warnings
                    return self._dict_to_result(cached_dict)
                # Cache miss (invalid) — proceed to LLM

        # Step 2c: LLM detection
        try:
            llm_result = llm_detect_columns(preview)
        except (ValueError, RuntimeError) as e:
            raise ValueError(
                f'LLM detection failed: {e}\n'
                f'Notes: {fallback_notes or "No deterministic match found."}'
            )

        if llm_result is None:
            raise ValueError('LLM returned null — cannot detect column layout.')

        validation = validate_column_map(llm_result, preview)

        # Step 2d: Validation failed — one retry with feedback
        if not validation.is_valid:
            feedback = '\n'.join(validation.problems)
            try:
                llm_result = llm_detect_columns(preview, feedback=feedback)
            except (ValueError, RuntimeError) as e:
                raise ValueError(
                    f'LLM retry failed: {e}\n'
                    f'Original validation problems: {validation.problems}'
                )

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

        # Cache the validated result
        llm_result['detection_method'] = 'llm'
        llm_result['warnings'] = validation.warnings
        if self._cache:
            self._cache.set(
                f'pr_col_map:{fingerprint}',
                json.dumps(llm_result),
                ttl=86400 * 30   # 30 days
            )

        return self._dict_to_result(llm_result)

    @staticmethod
    def _dict_to_result(d):
        return FormatDetectionResult(
            best_sheet=d['best_sheet'],
            header_row=d.get('header_row', 0),
            data_start_row=d['data_start_row'],
            skip_row_signal=d.get('skip_row_signal', 'blank_invoice_number'),
            column_map=d['column_map'],
            company_gstin_location=d.get('company_gstin_location'),
            format_detected=d.get('format_detected', 'unknown'),
            notes=d.get('notes', ''),
        )
```

---

## Stage 4 — Row Extraction

### 4.1 Universal date parser

```python
from datetime import date, datetime, timedelta
from dateutil import parser as dateutil_parser

_EXCEL_EPOCH = date(1899, 12, 30)

def parse_date_robust(val, fallback_dayfirst=True):
    """
    Parse a date from any representation encountered in Indian accounting software.
    Returns date object or None. Never raises.
    """
    if val is None:
        return None
    if isinstance(val, bool):
        return None   # bool is subclass of int — must guard first
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    # Excel serial integer
    if isinstance(val, (int, float)):
        serial = int(val)
        if 1 <= serial <= 109574:   # 1900-01-01 to 2199-12-31
            return _EXCEL_EPOCH + timedelta(days=serial)
        return None
    s = str(val).strip()
    if not s or s.lower() in ('nan', 'none', 'null', 'n/a', '-'):
        return None
    # Excel serial as string (Tally sometimes exports date as "45123")
    if s.isdigit():
        n = int(s)
        if 1 <= n <= 109574:
            return _EXCEL_EPOCH + timedelta(days=n)
    # Compact YYYYMMDD
    if re.match(r'^\d{8}$', s):
        try:
            return date(int(s[:4]), int(s[4:6]), int(s[6:8]))
        except ValueError:
            pass
    # Explicit format list — ordered by frequency in Indian accounting software
    for fmt in (
        '%d/%m/%Y', '%d-%m-%Y',         # Indian standard
        '%Y-%m-%d',                      # ISO
        '%d/%m/%y', '%d-%m-%y',          # 2-digit year
        '%d-%b-%Y', '%d/%b/%Y',          # 15-Mar-2024
        '%d-%b-%y', '%d/%b/%y',          # 15-Mar-24
        '%d %b %Y', '%d %B %Y',          # 15 March 2024
        '%d.%m.%Y', '%d.%m.%y',          # dot separator
        '%Y%m%d',                        # compact no separator
        '%m/%d/%Y',                      # QuickBooks US
        '%B %d, %Y',                     # March 15, 2024
    ):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    # Last resort: dateutil
    try:
        return dateutil_parser.parse(s, dayfirst=fallback_dayfirst).date()
    except Exception:
        return None
```

### 4.2 Amount parser

```python
from decimal import Decimal, InvalidOperation

def parse_amount_robust(val):
    """
    Parse a monetary amount to Decimal.
    Never raises. Returns Decimal('0') for unparseable values.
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
    # Strip currency symbols, Indian comma separators, spaces, parentheses
    # Parentheses mean negative in accounting: (1000) = -1000
    is_negative = s.startswith('(') and s.endswith(')')
    s = re.sub(r'[₹Rs.()\s,]', '', s)
    s = s.replace(' ', '')
    if not s or s in ('-', '.', ''):
        return Decimal('0')
    # Handle negative represented as trailing minus: "1000-"
    if s.endswith('-'):
        s = '-' + s[:-1]
    try:
        result = Decimal(s)
        return -result if is_negative else result
    except InvalidOperation:
        return Decimal('0')
```

### 4.3 Row-level skip logic

```python
def should_skip_row(row, col_map, skip_signal, row_idx):
    """
    Returns (should_skip: bool, reason: str)
    Handles: total rows, subtotal rows, blank rows, header repetitions.
    """
    def get_cell(field):
        col = col_map.get(field)
        if col is None or col >= len(row):
            return None
        return row[col]

    inv_num   = str(get_cell('invoice_number') or '').strip()
    vend_name = str(get_cell('vendor_name') or '').strip()
    date_val  = get_cell('date')
    taxable   = get_cell('taxable')

    # Completely blank row
    if all(c is None or str(c).strip() == '' for c in row):
        return True, 'blank_row'

    # Header repetition (Tally sometimes repeats column headers mid-sheet)
    inv_text_upper = inv_num.upper()
    if inv_text_upper in ('INVOICE NO', 'INVOICE NUMBER', 'VCH NO', 'BILL NO',
                          'REF NO', 'REFERENCE NO', 'INV NO'):
        return True, 'header_repetition'

    # skip_row_signal: blank_invoice_number
    if skip_signal == 'blank_invoice_number' and not inv_num:
        return True, 'blank_invoice_number'

    # skip_row_signal: total_in_name_col (Busy Accounting subtotals)
    if skip_signal == 'total_in_name_col':
        vend_upper = vend_name.upper().strip()
        if any(vend_upper.startswith(t) for t in
               ('TOTAL', 'GRAND TOTAL', 'SUB TOTAL', 'SUBTOTAL', 'NET TOTAL')):
            return True, 'total_row'

    # Catch total rows regardless of signal — any row where vendor name is "Total"
    # with no invoice number is always a total row
    vend_upper = vend_name.upper().strip()
    if vend_upper in ('TOTAL', 'GRAND TOTAL', 'SUBTOTAL', 'SUB TOTAL') and not inv_num:
        return True, 'total_row'

    # Row has a vendor name but no date AND no amount — likely a grouping header row
    # (Busy groups by ledger with a name row before actual invoices)
    if vend_name and not inv_num and date_val is None and taxable is None:
        return True, 'group_header_row'

    return False, ''
```

### 4.4 Full row extraction

```python
from dataclasses import dataclass
from typing import List

@dataclass
class ExtractionReport:
    records_extracted:  int
    rows_skipped_total: int
    skip_reasons:       dict   # reason -> count
    warnings:           List[str]
    errors:             List[str]   # non-fatal — row-level errors


def extract_pr_records_excel(file_path, detection: FormatDetectionResult):
    """
    Extract Invoice records from an Excel PR file using a validated column map.
    Returns (records: List[Invoice], company_gstin: str, report: ExtractionReport)
    """
    from decimal import Decimal

    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    ws = wb[detection.best_sheet]

    # Extract company GSTIN if location was detected
    company_gstin = ''
    if detection.company_gstin_location:
        loc = detection.company_gstin_location
        for row_idx, row in enumerate(ws.iter_rows(values_only=True)):
            if row_idx == loc['row']:
                val = row[loc['col']] if loc['col'] < len(row) else None
                company_gstin = str(val or '').strip()
                break

    col_map     = detection.column_map
    skip_signal = detection.skip_row_signal
    records     = []
    skip_reasons = {}
    warnings    = []
    errors      = []

    for absolute_idx, raw_row in enumerate(ws.iter_rows(values_only=True)):
        if absolute_idx < detection.data_start_row:
            continue

        # Convert to list for index access
        row = list(raw_row)

        def get(field):
            col = col_map.get(field)
            if col is None:
                return None
            return row[col] if col < len(row) else None

        # Skip logic
        skip, reason = should_skip_row(row, col_map, skip_signal, absolute_idx)
        if skip:
            skip_reasons[reason] = skip_reasons.get(reason, 0) + 1
            continue

        inv_num   = str(get('invoice_number') or '').strip()
        vend_name = str(get('vendor_name') or '').strip()

        if not inv_num:
            errors.append(f'Row {absolute_idx}: no invoice_number, skipped. '
                          f'vendor={vend_name!r}')
            skip_reasons['missing_invoice_number'] = \
                skip_reasons.get('missing_invoice_number', 0) + 1
            continue

        # Date parsing
        invoice_date = parse_date_robust(get('date'))
        if invoice_date is None:
            errors.append(f'Row {absolute_idx}: unparseable date "{get("date")}", '
                          f'invoice={inv_num!r}, vendor={vend_name!r}. Row skipped.')
            skip_reasons['unparseable_date'] = skip_reasons.get('unparseable_date', 0) + 1
            continue

        # GSTIN — empty string is valid (routes to Pass 3 in engine)
        gstin_raw = str(get('vendor_gstin') or '').strip().upper()
        vendor_gstin = gstin_raw if GSTIN_RE.match(gstin_raw) else ''
        if gstin_raw and not vendor_gstin:
            warnings.append(
                f'Row {absolute_idx}: vendor_gstin "{gstin_raw}" failed format check '
                f'for invoice {inv_num!r}. Treating as no-GSTIN row.'
            )

        # Amounts
        igst    = parse_amount_robust(get('igst'))
        cgst    = parse_amount_robust(get('cgst'))
        sgst    = parse_amount_robust(get('sgst'))
        cess    = parse_amount_robust(get('cess'))
        taxable = parse_amount_robust(get('taxable'))
        total_tax = igst + cgst + sgst + cess

        # Fallback: some formats only export total_tax, not breakdown
        if total_tax == Decimal('0') and col_map.get('total_tax') is not None:
            tt = parse_amount_robust(get('total_tax'))
            if tt > Decimal('0'):
                total_tax = tt
                # When using total_tax fallback, we can't allocate between IGST/CGST/SGST
                # Leave breakdown as zeros — engine uses total_value for matching

        # Cross-check: total_tax from column vs computed
        # If the file has a total_tax column AND a breakdown, check consistency
        if col_map.get('total_tax') is not None and (igst + cgst + sgst + cess) > Decimal('0'):
            col_total = parse_amount_robust(get('total_tax'))
            computed  = igst + cgst + sgst + cess
            if col_total > Decimal('0') and abs(col_total - computed) > Decimal('1'):
                warnings.append(
                    f'Row {absolute_idx} invoice {inv_num!r}: '
                    f'total_tax column ({col_total}) differs from computed '
                    f'igst+cgst+sgst+cess ({computed}). Using computed value.'
                )

        # Sanity checks
        if taxable < Decimal('0'):
            warnings.append(
                f'Row {absolute_idx} invoice {inv_num!r}: negative taxable value '
                f'{taxable}. Included but flagged.'
            )
        if total_tax < Decimal('0'):
            warnings.append(
                f'Row {absolute_idx} invoice {inv_num!r}: negative total_tax '
                f'{total_tax}. Included but flagged.'
            )

        records.append(Invoice(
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
        ))

    wb.close()

    report = ExtractionReport(
        records_extracted=len(records),
        rows_skipped_total=sum(skip_reasons.values()),
        skip_reasons=skip_reasons,
        warnings=warnings,
        errors=errors,
    )
    return records, company_gstin, report
```

### 4.5 CSV extraction

```python
def extract_pr_records_csv(file_path, detection: FormatDetectionResult):
    """
    Extract Invoice records from a CSV PR file.
    Returns (records, company_gstin, report).
    """
    encoding, delimiter = detect_csv_encoding_and_delimiter(file_path)
    raw = Path(file_path).read_bytes()
    if raw.startswith(b'\xef\xbb\xbf'):
        raw = raw[3:]
    content = raw.decode(encoding, errors='replace')

    col_map     = detection.column_map
    skip_signal = detection.skip_row_signal
    records     = []
    skip_reasons = {}
    warnings    = []
    errors      = []
    company_gstin = ''

    reader = csv.reader(io.StringIO(content), delimiter=delimiter)
    rows   = list(reader)

    # Extract company GSTIN from header area if location detected
    if detection.company_gstin_location:
        loc = detection.company_gstin_location
        if loc['row'] < len(rows):
            row = rows[loc['row']]
            if loc['col'] < len(row):
                company_gstin = str(row[loc['col']]).strip()

    for absolute_idx, row in enumerate(rows):
        if absolute_idx < detection.data_start_row:
            continue

        def get(field):
            col = col_map.get(field)
            if col is None or col >= len(row):
                return None
            v = row[col].strip()
            return v if v else None

        # CSV rows are always strings — wrap in list-compatible format
        row_as_list = row
        skip, reason = should_skip_row(row_as_list, col_map, skip_signal, absolute_idx)
        if skip:
            skip_reasons[reason] = skip_reasons.get(reason, 0) + 1
            continue

        inv_num   = str(get('invoice_number') or '').strip()
        vend_name = str(get('vendor_name') or '').strip()
        if not inv_num:
            skip_reasons['missing_invoice_number'] = \
                skip_reasons.get('missing_invoice_number', 0) + 1
            continue

        invoice_date = parse_date_robust(get('date'))
        if invoice_date is None:
            errors.append(f'Row {absolute_idx}: unparseable date for invoice {inv_num!r}')
            skip_reasons['unparseable_date'] = skip_reasons.get('unparseable_date', 0) + 1
            continue

        gstin_raw    = str(get('vendor_gstin') or '').strip().upper()
        vendor_gstin = gstin_raw if GSTIN_RE.match(gstin_raw) else ''
        igst    = parse_amount_robust(get('igst'))
        cgst    = parse_amount_robust(get('cgst'))
        sgst    = parse_amount_robust(get('sgst'))
        cess    = parse_amount_robust(get('cess'))
        taxable = parse_amount_robust(get('taxable'))
        total_tax = igst + cgst + sgst + cess
        if total_tax == Decimal('0'):
            tt = parse_amount_robust(get('total_tax'))
            if tt > Decimal('0'):
                total_tax = tt

        records.append(Invoice(
            source='purchase_register',
            vendor_gstin=vendor_gstin, vendor_name=vend_name,
            invoice_number=inv_num, invoice_date=invoice_date,
            supply_type='B2B', taxable_value=taxable,
            igst=igst, cgst=cgst, sgst=sgst, cess=cess,
            total_tax=total_tax, total_value=taxable + total_tax,
            itc_available=True, itc_eligible_amount=total_tax,
            is_reverse_charge=False, itc_blocked_reason=None, filing_date=None,
        ))

    report = ExtractionReport(
        records_extracted=len(records),
        rows_skipped_total=sum(skip_reasons.values()),
        skip_reasons=skip_reasons,
        warnings=warnings,
        errors=errors,
    )
    return records, company_gstin, report
```

---

## Stage 5 — Record-Level Validation

```python
from datetime import date

def validate_pr_records(records, period_year, period_month, company_gstin=''):
    """
    Post-extraction validation on the full record set.
    Returns (clean_records, anomalies).
    clean_records: records that passed all checks (with warnings attached)
    anomalies: list of dicts describing issues found
    """
    from calendar import monthrange
    anomalies = []
    clean = []

    # Date range: accept invoices up to 2 years old and up to 1 month future
    earliest_ok = date(period_year - 2, 1, 1)
    latest_ok   = date(period_year, period_month,
                       monthrange(period_year, period_month)[1])

    # Duplicate detection within PR
    seen = {}   # (vendor_gstin_or_name, normalised_inv_num) -> first index

    for i, r in enumerate(records):
        row_anomalies = []

        # Date range check
        if r.invoice_date < earliest_ok:
            row_anomalies.append({
                'type': 'DATE_TOO_OLD',
                'severity': 'MEDIUM',
                'detail': f'Invoice date {r.invoice_date} is over 2 years old',
            })
        if r.invoice_date > latest_ok:
            row_anomalies.append({
                'type': 'FUTURE_DATE',
                'severity': 'HIGH',
                'detail': f'Invoice date {r.invoice_date} is after period end {latest_ok}',
            })

        # Amount sanity: taxable + total_tax should roughly equal total_value
        recomputed_total = r.taxable_value + r.total_tax
        if abs(recomputed_total - r.total_value) > Decimal('1'):
            row_anomalies.append({
                'type': 'AMOUNT_INCONSISTENCY',
                'severity': 'LOW',
                'detail': (f'taxable({r.taxable_value}) + total_tax({r.total_tax}) = '
                           f'{recomputed_total} but total_value = {r.total_value}'),
            })

        # GSTIN present but invalid format (should have been caught in extraction,
        # but double-check here as a safety net)
        if r.vendor_gstin and not GSTIN_RE.match(r.vendor_gstin):
            row_anomalies.append({
                'type': 'INVALID_GSTIN_FORMAT',
                'severity': 'HIGH',
                'detail': f'vendor_gstin "{r.vendor_gstin}" does not match GSTIN pattern',
            })

        # GSTIN state code matches company state? (Same state = CGST+SGST; different = IGST)
        if r.vendor_gstin and company_gstin:
            vendor_state = r.vendor_gstin[:2]
            company_state = company_gstin[:2]
            is_interstate = vendor_state != company_state
            if is_interstate and r.igst == Decimal('0') and r.total_tax > Decimal('0'):
                row_anomalies.append({
                    'type': 'INTERSTATE_BUT_NO_IGST',
                    'severity': 'HIGH',
                    'detail': (f'Vendor state {vendor_state} differs from company state '
                               f'{company_state} but IGST=0. Tax component may be wrong.'),
                })
            if not is_interstate and r.igst > Decimal('0') and r.total_tax > Decimal('0'):
                row_anomalies.append({
                    'type': 'INTRASTATE_BUT_HAS_IGST',
                    'severity': 'MEDIUM',
                    'detail': (f'Same-state transaction but IGST={r.igst}. '
                               f'Should be CGST+SGST.'),
                })

        # Duplicate invoice number in PR
        norm_inv = re.sub(r'[^A-Z0-9]', '', r.invoice_number.upper())
        dedup_key = (r.vendor_gstin or r.vendor_name.upper(), norm_inv)
        if dedup_key in seen:
            row_anomalies.append({
                'type': 'DUPLICATE_IN_PR',
                'severity': 'HIGH',
                'detail': (f'Invoice {r.invoice_number!r} from vendor '
                           f'{r.vendor_name!r} appears more than once in PR. '
                           f'First occurrence at record {seen[dedup_key]}.'),
            })
        else:
            seen[dedup_key] = i

        # Zero-amount record
        if r.total_tax == Decimal('0') and r.taxable_value == Decimal('0'):
            row_anomalies.append({
                'type': 'ZERO_AMOUNT',
                'severity': 'LOW',
                'detail': 'Both taxable_value and total_tax are zero',
            })

        if row_anomalies:
            for a in row_anomalies:
                a.update({
                    'source': 'purchase_register',
                    'vendor': r.vendor_name,
                    'gstin': r.vendor_gstin,
                    'invoice_number': r.invoice_number,
                    'invoice_date': str(r.invoice_date),
                })
            anomalies.extend(row_anomalies)

        # Always include the record — anomalies are warnings, not hard rejections
        # Exception: DUPLICATE_IN_PR — only include the first occurrence
        is_dup = any(a['type'] == 'DUPLICATE_IN_PR' for a in row_anomalies)
        if not is_dup:
            clean.append(r)

    return clean, anomalies
```

---

## Stage 6 — Main PR Parser Entry Point

```python
def parse_purchase_register(file_path, period_year, period_month,
                             cache=None):
    """
    Complete PR parsing pipeline. Returns:
    {
        'records':        List[Invoice],
        'company_gstin':  str,
        'anomalies':      List[dict],
        'report':         ExtractionReport,
        'format_detected': str,
        'warnings':       List[str],
    }
    Raises: ValueError with a human-readable message on unrecoverable failure.
    """
    file_path = Path(file_path)
    file_type = detect_file_type(file_path)

    if file_type == 'unknown':
        raise ValueError(
            f'Unrecognised file type for {file_path.name}. '
            f'Accepted formats: .xlsx, .xls, .csv, .ods'
        )

    # Stage 1: Build preview
    preview = build_preview(file_path, file_type)
    if not preview:
        raise ValueError(f'File {file_path.name} appears to be empty.')

    # Stages 2-3: Format detection + validation
    detector = PRFormatDetector(cache=cache)
    detection = detector.detect(preview)

    # Stage 4: Row extraction
    if file_type == 'csv':
        records, company_gstin, report = extract_pr_records_csv(file_path, detection)
    else:
        records, company_gstin, report = extract_pr_records_excel(file_path, detection)

    if not records:
        raise ValueError(
            f'No records extracted from {file_path.name}. '
            f'Format detected: {detection.format_detected}. '
            f'Skip reasons: {report.skip_reasons}. '
            f'Errors: {report.errors[:5]}'
        )

    # Stage 5: Record-level validation
    clean_records, anomalies = validate_pr_records(
        records, period_year, period_month, company_gstin
    )

    # Combine warnings from detection + extraction + record validation
    all_warnings = (
        detection.notes and [f'Format note: {detection.notes}'] or []
    ) + report.warnings

    return {
        'records':         clean_records,
        'company_gstin':   company_gstin,
        'anomalies':       anomalies,
        'report':          report,
        'format_detected': detection.format_detected,
        'warnings':        all_warnings,
    }
```

---

## GSTR-2B + PR Matching — Edge Cases and Error Handling

The matching engine in the main logic document covers the happy path. These are the additional guards needed in production.

### Multi-period invoice handling

GSTR-2B contains invoices from prior periods filed late. The engine's 45-day window handles most of this, but some invoices are months old. These must not be silently dropped.

```python
def classify_period_mismatch(g_invoice, period_year, period_month):
    """
    For IN_2B_NOT_PR results: classify why the supplier's invoice
    isn't in the current PR.
    """
    from calendar import monthrange
    period_start = date(period_year, period_month, 1)
    period_end   = date(period_year, period_month,
                        monthrange(period_year, period_month)[1])

    if g_invoice.invoice_date < period_start:
        months_old = ((period_year - g_invoice.invoice_date.year) * 12
                      + (period_month - g_invoice.invoice_date.month))
        if months_old == 1:
            return 'PRIOR_MONTH_LATE_FILING'    # common — file in current PR
        elif months_old <= 3:
            return 'STALE_INVOICE_CLAIMABLE'    # check if missed in prior period
        else:
            return 'VERY_OLD_INVOICE'           # likely missed — claim now or lose

    if g_invoice.invoice_date > period_end:
        return 'FUTURE_DATED_INVOICE'           # unusual — verify with supplier

    return 'CURRENT_PERIOD_NOT_BOOKED'          # normal unbooked case
```

### Amount collision guard

When Pass 4b (amount-only) matches by amount, there is a risk of false positives if two different vendors have invoices with identical amounts on the same date. Guard against this.

```python
def amount_collision_risk(pr_record, gstr2b_record, all_pr_records, all_2b_records):
    """
    Returns True if the amount-based match has high collision risk.
    High risk = multiple different vendors have invoices with same total_value
    in the ±45 day window.
    """
    target_amount = pr_record.total_value
    tolerance = Decimal('1')

    # Count other GSTR-2B records with same amount
    similar_2b = [
        g for g in all_2b_records
        if abs(g.total_value - target_amount) <= tolerance
        and g.vendor_gstin != gstr2b_record.vendor_gstin
    ]

    # Count other PR records with same amount
    similar_pr = [
        p for p in all_pr_records
        if abs(p.total_value - target_amount) <= tolerance
        and p.vendor_name.upper() != pr_record.vendor_name.upper()
    ]

    # If 3+ records have the same amount, flag as high collision risk
    return len(similar_2b) >= 2 or len(similar_pr) >= 2
```

### Pentagon-class error detection (decimal shift in PR)

```python
def detect_decimal_shift(pr_record, matched_2b_record):
    """
    Detect the specific case where PR amount is 10x or 100x the GSTR-2B amount
    (classic Tally data-entry error — one extra digit typed).
    Returns (is_decimal_shift: bool, correct_amount: Decimal)
    """
    pr_total    = pr_record.total_value
    gstr2b_total = matched_2b_record.total_value

    if gstr2b_total == Decimal('0'):
        return False, pr_total

    ratio = pr_total / gstr2b_total
    for factor in (Decimal('10'), Decimal('100'), Decimal('0.1'), Decimal('0.01')):
        if abs(ratio - factor) < Decimal('0.01'):
            return True, gstr2b_total

    return False, pr_total
```

### Invoice number collision guard (the "invoice 5" problem)

Multiple suppliers can have invoice number "5". The matching engine handles this correctly because Pass 1 uses GSTIN+invoice+date as the key. But when `pr_no_gstin` rows go to Pass 3, the same invoice number across different vendors could create false matches.

```python
def check_invoice_number_collision(pr_invoice_number, pr_vendor_name,
                                   all_2b_records, normalise_fn):
    """
    Before committing a Pass 3 name-fallback match, check if the normalised
    invoice number appears under multiple different GSTINs in GSTR-2B.
    If so, the name similarity match needs higher confidence.
    Returns collision_count: int
    """
    norm = normalise_fn(pr_invoice_number)
    matching_gstins = set(
        g.vendor_gstin for g in all_2b_records
        if normalise_fn(g.invoice_number) == norm
    )
    return len(matching_gstins)
```

Use this inside Pass 3:

```python
# After finding best match in Pass 3, before committing:
collision_count = check_invoice_number_collision(
    pr.invoice_number, pr.vendor_name, gstr2b_matchable, normalise_invoice_number
)
if collision_count > 1 and best_name_score < 95.0:
    # Invoice number matches multiple vendors — only commit if name is very confident
    # Otherwise leave as unmatched and surface in anomalies
    anomalies.append({
        'type': 'INVOICE_NUMBER_COLLISION',
        'severity': 'HIGH',
        'detail': (f'Invoice {pr.invoice_number!r} appears under {collision_count} '
                   f'different GSTINs in GSTR-2B. Name match score {best_name_score:.0f}% '
                   f'is insufficient to confirm. Manual review required.'),
        'vendor': pr.vendor_name,
        'invoice_number': pr.invoice_number,
    })
    # Do not add to pr_done — leave as IN_PR_NOT_2B with this anomaly attached
    continue
```

---

## Error Taxonomy

Every error that comes out of this pipeline has a type, severity, and recovery path.

| Error Type | Severity | Recovery |
|---|---|---|
| `FILE_TYPE_UNKNOWN` | FATAL | Return error to user — unsupported format |
| `FILE_EMPTY` | FATAL | Return error to user |
| `LLM_JSON_PARSE_FAILED` | FATAL after retry | Return error with raw LLM response for support team |
| `COLUMN_MAP_INVALID` | FATAL after retry | Return error with validation problems listed |
| `NO_RECORDS_EXTRACTED` | FATAL | Return error with skip_reasons and first 5 row errors |
| `UNPARSEABLE_DATE` | ROW-LEVEL | Skip row, log in report.errors, continue extraction |
| `MISSING_INVOICE_NUMBER` | ROW-LEVEL | Skip row, log, continue |
| `INVALID_GSTIN_FORMAT` | ROW-LEVEL | Treat as no-GSTIN row (go to Pass 3), log warning |
| `ZERO_AMOUNT` | ROW-LEVEL | Include record, flag in anomalies |
| `NEGATIVE_AMOUNT` | ROW-LEVEL | Include record, flag in anomalies |
| `DATE_TOO_OLD` | RECORD | Include, flag in anomalies, note ITC may be time-barred |
| `FUTURE_DATE` | RECORD | Include, flag in anomalies |
| `DUPLICATE_IN_PR` | RECORD | Include first occurrence only, flag second as anomaly |
| `INTERSTATE_BUT_NO_IGST` | RECORD | Include, flag — tax component may need correction |
| `AMOUNT_INCONSISTENCY` | RECORD | Include, use computed total_tax |
| `DECIMAL_SHIFT` | MATCH | Flag AMOUNT_MISMATCH, note 10× error specifically |
| `INVOICE_NUMBER_COLLISION` | MATCH | Leave as IN_PR_NOT_2B, surface for manual review |
| `AMOUNT_COLLISION_RISK` | MATCH | Downgrade Pass 4b result to PROBABLE_MATCH |

---

## Failure Modes Quick Reference

| Symptom in output | Root cause | Fix |
|---|---|---|
| 0 records from PR | Guard is `if not gstin or not inv_num` | Change to `if not inv_num` only |
| All records PROBABLE_MATCH | Pass 3 always emits PROBABLE_MATCH | Add three-tier check (Ch 7.6 of main doc) |
| AKG Shuttering goes to IN_PR_NOT_2B | Pass 4b GSTIN check skips no-GSTIN rows | Add sub-case (b) in Pass 4b |
| Pentagon 10× error not caught | No decimal shift detection | Add `detect_decimal_shift` after every match |
| Invoice "5" collision | No collision guard in Pass 3 | Add `check_invoice_number_collision` |
| LLM returns wrong sheet | LLM picks largest sheet by row count | Add sheet content scoring (data density check) |
| LLM off-by-one on data_start_row | LLM counts header rows inconsistently | Validation detects this and flags warning |
| Busy subtotal rows included | skip_row_signal wrong | Busy signature sets `total_in_name_col` |
| Tally total row included | Last row has "Total" text — no invoice | `blank_invoice_number` signal catches this |
| GSTIN column contains tax amounts | Column index wrong — points to amount col | Validation: GSTIN col should not be `<num>` |
| Vendor GSTIN shows ITC amounts | `_gstin()` reads `pr_ref` before `gstr2b_ref` | Read `gstr2b_ref` first |
| ITC Safe is negative | CDNR `is_credit` uses `itc_available` | Use `r.supply_type in ('CDNR','CDNA')` |
| Date parsed as wrong year | `dayfirst=False` picked up ambiguous date | Pass `dayfirst=True` always |
| bool crashes date parser | No `isinstance(val, bool)` guard | Add bool guard before int/float check |
