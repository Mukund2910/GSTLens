from __future__ import annotations

import csv
import io
import re
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from pathlib import Path
from typing import Any, Optional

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
    'vendor_gstin': ['gstin', 'gst number', 'gst no', 'tax id', 'supplier gst',
                     'vendor gst', 'supplier gstin', 'vendor gstin', 'gstn no'],
    'invoice_number': ['invoice number', 'invoice no', 'invoice#', 'bill no',
                       'ref no', 'voucher no', 'inv no', 'tax invoice no', 'invoice'],
    'date': ['date', 'invoice date', 'bill date', 'voucher date', 'inv date'],
    'taxable': ['taxable value', 'taxable amount', 'taxable amt', 'taxable'],
    'igst': ['igst', 'igst amount', 'igst amt', 'integrated gst'],
    'cgst': ['cgst', 'cgst amount', 'cgst amt', 'central gst'],
    'sgst': ['sgst', 'sgst amount', 'sgst amt', 'state gst', 'utgst'],
    'cess': ['cess', 'cess amount', 'cess amt'],
    'total': ['total', 'grand total', 'invoice amount', 'total amount',
              'bill amount', 'net amount'],
    'vendor_name': ['vendor name', 'supplier name', 'party name', 'party',
                    'vendor', 'supplier'],
}


def _fuzzy_map_header(header: str) -> Optional[str]:
    """Map a raw column header to a standard field name via fuzzy matching."""
    normalized = header.strip().lower()
    best_field: Optional[str] = None
    best_score = 0
    for field, variants in _FUZZY_FIELDS.items():
        match = process.extractOne(normalized, variants, scorer=fuzz.ratio)
        if match and match[1] > best_score and match[1] >= 75:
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
    required = {'vendor_gstin', 'invoice_number', 'date', 'taxable'}
    missing = required - col_index.keys()
    if missing:
        raise PRParseError(
            ErrorCode.PR_MISSING_REQUIRED_COLUMNS,
            f'{file_path}: missing required columns: {missing}',
        )


# ── Main parser ───────────────────────────────────────────────────────────────

class PRParser(BaseParser):
    """Parse purchase registers from 8 source systems.

    Detection order: TALLY_ERP9 > TALLY_PRIME > BUSY > ZOHO >
    QUICKBOOKS > MARG > MANUAL_EXCEL > CSV_GENERIC (by extension).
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
            system, header_row_idx, header_row = self._detect_system(fp)
            return self._parse_excel(fp, system, header_row_idx, header_row)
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
        system, _, _ = self._detect_system(fp)
        return system

    # ── Excel detection ───────────────────────────────────────────────────────

    def _detect_system(
        self, file_path: Path
    ) -> tuple[SourceSystem, int, tuple]:
        """Load first ~15 rows to detect the source system.

        Returns (system, header_row_index, header_row_tuple).
        """
        try:
            wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        except Exception as exc:
            raise PRParseError(ErrorCode.PR_FORMAT_UNRECOGNISED, str(exc)) from exc

        ws = wb.active

        preview_rows: list[tuple] = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            preview_rows.append(row)
            if i >= 14:
                break
        wb.close()

        # Try each known system in priority order
        for system in _DETECTION_ORDER:
            required = _DETECTION_COLS[system]
            for row_idx, row in enumerate(preview_rows):
                header_set = {str(c).strip() for c in row if c is not None}
                if required <= header_set:
                    return system, row_idx, row

        # Fall back to fuzzy (Manual Excel): look for GSTIN + invoice_number match
        for row_idx, row in enumerate(preview_rows):
            col_index = _build_fuzzy_col_index(row)
            if 'vendor_gstin' in col_index and 'invoice_number' in col_index:
                return SourceSystem.MANUAL_EXCEL, row_idx, row

        raise PRParseError(
            ErrorCode.PR_FORMAT_UNRECOGNISED,
            f'Cannot detect source system for: {file_path}',
        )

    # ── Excel parsing ─────────────────────────────────────────────────────────

    def _parse_excel(
        self,
        file_path: Path,
        system: SourceSystem,
        header_row_idx: int,
        header_row: tuple,
    ) -> list[InvoiceRecord]:
        if system == SourceSystem.MANUAL_EXCEL:
            col_index = _build_fuzzy_col_index(header_row)
        else:
            col_index = _build_col_index(header_row, _COL_ALIASES[system])

        _check_required_cols(col_index, file_path)

        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        ws = wb.active
        records: list[InvoiceRecord] = []

        for absolute_idx, row in enumerate(ws.iter_rows(values_only=True)):
            if absolute_idx <= header_row_idx:
                continue  # skip title + header rows
            rd = _row_dict(row, col_index)

            # System-specific row-skip logic
            if system == SourceSystem.TALLY_ERP9 and _is_tally_total_row(rd):
                continue
            if system == SourceSystem.TALLY_PRIME and _is_tally_total_row(rd):
                continue
            if system == SourceSystem.BUSY and _is_busy_summary_row(rd):
                continue

            # Skip blank rows (all fields None)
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
            raw_source_key=rk,
        )
