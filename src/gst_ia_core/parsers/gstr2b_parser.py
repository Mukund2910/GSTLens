from __future__ import annotations

import json
import re
from datetime import date as _date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Optional

from gst_ia_core.models.invoice import InvoiceRecord, SupplyType
from gst_ia_core.models.request import ErrorCode
from gst_ia_core.matching.normaliser import normalise_date
from gst_ia_core.parsers.base import BaseParser

# ─── Excel column maps (0-based) — confirmed from GSTN GSTR-2B portal download ─

# B2B — regular invoices; data starts at row 7 (1-indexed)
_COL_B2B = dict(
    gstin=0, name=1, inv_num=2, inv_type=3, inv_date=4,
    inv_value=5, pos=6, rchrg=7, taxable=8,
    igst=9, cgst=10, sgst=11, cess=12,
    period=13, filing_date=14, itcavl=15,
)

# B2BA — amended B2B; data starts at row 8 (3-row merged header)
# Cols 0-1 are original invoice details kept for cross-reference
_COL_B2BA = dict(
    orig_inv_num=0, orig_inv_date=1,
    gstin=2, name=3, inv_num=4, inv_type=5, inv_date=6,
    inv_value=7, pos=8, rchrg=9, taxable=10,
    igst=11, cgst=12, sgst=13, cess=14,
)

# B2B-CDNR — credit/debit notes from registered suppliers; data row 7
_COL_CDNR = dict(
    gstin=0, name=1, note_num=2, note_type=3, note_supply_type=4,
    note_date=5, note_value=6, pos=7, rchrg=8, taxable=9,
    igst=10, cgst=11, sgst=12, cess=13,
    itc_reduced=14,   # "Yes" = credit note reduces ITC, "No" = debit note adds ITC
)

# B2B-CDNRA — amendments to CDNR; data row 8
# Cols 0-2 = original note type/num/date; GSTIN starts at col 3
_COL_CDNRA = dict(
    orig_note_type=0, orig_note_num=1, orig_note_date=2,
    gstin=3, name=4, note_num=5, note_type=6, note_supply_type=7,
    note_date=8, note_value=9, pos=10, rchrg=11, taxable=12,
    igst=13, cgst=14, sgst=15, cess=16,
)

# B2B-DNR — standalone debit note sheet; data row 7
_COL_DNR = dict(
    gstin=0, name=1, note_num=2, note_type=3, note_supply_type=4,
    note_date=5, note_value=6, pos=7, rchrg=8, taxable=9,
    igst=10, cgst=11, sgst=12, cess=13,
    period=14, filing_date=15,
)

# B2B-DNRA — amendments to DNR; data row 8
_COL_DNRA = dict(
    orig_note_num=0, orig_note_date=1,
    gstin=2, name=3, note_num=4, note_type=5, note_supply_type=6,
    note_date=7, note_value=8, pos=9, rchrg=10, taxable=11,
    igst=12, cgst=13, sgst=14, cess=15,
)

# ECO — e-commerce operator supplies; data row 7 (no reverse charge column)
_COL_ECO = dict(
    gstin=0, name=1, doc_num=2, doc_type=3, doc_date=4,
    doc_value=5, pos=6, taxable=7,
    igst=8, cgst=9, sgst=10, cess=11,
    period=12, filing_date=13, itcavl=14,
)

# ECOA — amendments to ECO; data row 8
_COL_ECOA = dict(
    orig_doc_num=0, orig_doc_date=1,
    gstin=2, name=3, doc_num=4, doc_type=5, doc_date=6,
    doc_value=7, pos=8, taxable=9,
    igst=10, cgst=11, sgst=12, cess=13,
)

# ISD — Input Service Distributor; data row 7 (no taxable value)
_COL_ISD = dict(
    gstin=0, name=1, doc_type=2, doc_num=3, doc_date=4,
    orig_inv_num=5, orig_inv_date=6,
    igst=7, cgst=8, sgst=9, cess=10,
    period=11, filing_date=12, eligibility=13,
)

# ISDA — amendments to ISD; data row 8
# Cols 0-2 = original doc type/num/date; GSTIN at col 3; tax at cols 10-13; eligibility at col 16
_COL_ISDA = dict(
    orig_doc_type=0, orig_doc_num=1, orig_doc_date=2,
    gstin=3, name=4, doc_type=5, doc_num=6, doc_date=7,
    orig_inv_num=8, orig_inv_date=9,
    igst=10, cgst=11, sgst=12, cess=13,
    period=14, filing_date=15, eligibility=16,
)

# IMPG — import of goods via customs; data row 7 (NO supplier GSTIN)
_COL_IMPG = dict(
    icegate_ref_date=0, port_code=1, boe_num=2, boe_date=3,
    taxable=4, igst=5, cess=6,
)

# IMPGA — amendments to IMPG; data row 8
_COL_IMPGA = dict(
    orig_boe_num=0, orig_boe_date=1,
    icegate_ref_date=2, port_code=3, boe_num=4, boe_date=5,
    taxable=6, igst=7, cess=8,
)

# IMPGSEZ — import from SEZ units; data row 7 (has supplier GSTIN)
_COL_IMPGSEZ = dict(
    gstin=0, name=1, icegate_ref_date=2, port_code=3,
    boe_num=4, boe_date=5, taxable=6, igst=7, cess=8,
)

# IMPGSEZA — amendments to IMPGSEZ; data row 8
_COL_IMPGSEZA = dict(
    orig_boe_num=0, orig_boe_date=1,
    gstin=2, name=3, icegate_ref_date=4, port_code=5,
    boe_num=6, boe_date=7, taxable=8, igst=9, cess=10,
)

_GSTIN_RE = re.compile(r'^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]$')


# ─── Module-level helpers ─────────────────────────────────────────────────────

def _dec(value: Any, default: Decimal = Decimal('0')) -> Decimal:
    if value is None:
        return default
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return default


def _itc_available(itcavl: Any) -> bool:
    return str(itcavl).upper() == 'Y'


def _is_reverse_charge(rchrg: Any) -> bool:
    return str(rchrg).upper() == 'Y'


def _excel_date_str(val: Any) -> str:
    """Convert openpyxl datetime or DD/MM/YYYY string → DD-MM-YYYY."""
    if val is None:
        return ''
    if hasattr(val, 'strftime'):
        return val.strftime('%d-%m-%Y')
    return str(val).strip().replace('/', '-')


def _cell(row: tuple, idx: int) -> Any:
    return row[idx] if row and len(row) > idx else None


def _cell_str(row: tuple, idx: int) -> str:
    return str(_cell(row, idx) or '').strip()


def _yes_no(val: Any) -> str:
    return 'Y' if str(val or '').strip().upper() in ('YES', 'Y') else 'N'


def _find_data_start(ws: Any, gstin_col: int = 0, default_row: int = 7) -> int:
    """Scan up to 20 rows to find the first row where gstin_col has a valid GSTIN."""
    for row_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=20, values_only=True), start=1):
        if not row or len(row) <= gstin_col:
            continue
        if _GSTIN_RE.match(str(row[gstin_col] or '').strip().upper()):
            return row_idx
    return default_row


# ─── Schema helpers (JSON only) ───────────────────────────────────────────────

def _detect_schema_version(root: dict) -> str:
    if 'data' in root:
        data = root['data']
        if isinstance(data, dict) and 'docdata' in data:
            return 'v3'
        return 'v2'
    if any(k in root for k in ('b2b', 'b2ba', 'cdnr', 'cdna', 'isd', 'impg', 'impgsez')):
        return 'v1'
    raise GSTR2BParseError(
        ErrorCode.GSTR2B_SCHEMA_VERSION_UNKNOWN,
        'Cannot detect GSTR-2B schema version: unrecognised top-level keys',
    )


def _get_doc_section(root: dict, version: str) -> dict:
    if version == 'v3':
        return root['data']['docdata']
    if version == 'v2':
        return root['data']
    return root  # v1


class GSTR2BParseError(ValueError):
    def __init__(self, code: ErrorCode, detail: str) -> None:
        super().__init__(detail)
        self.code = code


class GSTR2BParser(BaseParser):
    """Parse GSTR-2B files — JSON (v1/v2/v3) and GSTN portal Excel download (all 29 sheets).

    raw_source_key format: raw:{tenant_id}:{job_id}:{supply_type}:{supplier_gstin}:{invoice_number}
    """

    def __init__(self, tenant_id: str, job_id: str) -> None:
        self._tenant_id = tenant_id
        self._job_id = job_id

    def parse(self, file_path: Path) -> list[InvoiceRecord]:
        file_path = Path(file_path)
        suffix = file_path.suffix.lower()
        if suffix in ('.xlsx', '.xls'):
            return self._parse_excel(file_path)
        return self._parse_json(file_path)

    # ── Excel parsing — GSTN portal download ─────────────────────────────────

    def _parse_excel(self, file_path: Path) -> list[InvoiceRecord]:
        try:
            import openpyxl
            wb = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
        except Exception as exc:
            raise GSTR2BParseError(
                ErrorCode.GSTR2B_PARSE_FAILED, f'Cannot open Excel file: {exc}'
            ) from exc

        smap = {s.strip().upper(): s for s in wb.sheetnames}
        records: list[InvoiceRecord] = []

        def _try(key: str, method, **kw) -> None:
            actual = smap.get(key.upper())
            if actual:
                try:
                    records.extend(method(wb[actual], **kw))
                except Exception:
                    pass  # skip unreadable/empty sheets

        # ── Regular data sheets ──
        _try('B2B',      self._xl_b2b)
        _try('B2BA',     self._xl_b2ba)
        _try('B2B-CDNR', self._xl_cdnr)
        _try('B2B-CDNRA', self._xl_cdnra)
        _try('B2B-DNR',  self._xl_dnr)
        _try('B2B-DNRA', self._xl_dnra)
        _try('ECO',      self._xl_eco)
        _try('ECOA',     self._xl_ecoa)
        _try('ISD',      self._xl_isd)
        _try('ISDA',     self._xl_isda)
        _try('IMPG',     self._xl_impg)
        _try('IMPGA',    self._xl_impga)
        _try('IMPGSEZ',  self._xl_impgsez)
        _try('IMPGSEZA', self._xl_impgseza)

        # ── Rule 37A ITC Reversal sheets (same structure as B2B/B2BA) ──
        for itc_key in ('B2B (ITC REVERSAL)', 'B2B(ITC REVERSAL)', 'B2B - ITC REVERSAL'):
            _try(itc_key, self._xl_b2b, supply_type=SupplyType.ITC_REVERSAL)
        for itc_key in ('B2BA (ITC REVERSAL)', 'B2BA(ITC REVERSAL)', 'B2BA - ITC REVERSAL', 'B2BA ITC REVERSAL'):
            _try(itc_key, self._xl_b2ba, supply_type=SupplyType.ITC_REVERSAL)

        # ── IMS Rejected sheets — ITC cannot be claimed ──
        for base, method in [
            ('B2B',      self._xl_b2b),
            ('B2BA',     self._xl_b2ba),
            ('B2B-CDNR', self._xl_cdnr),
            ('B2B-CDNRA', self._xl_cdnra),
            ('ECO',      self._xl_eco),
            ('ECOA',     self._xl_ecoa),
            ('ISD',      self._xl_isd),
            ('ISDA',     self._xl_isda),
        ]:
            for fmt in (f'{base}(REJECTED)', f'{base} (REJECTED)', f'{base}(REJECT)', f'{base} (REJECT)'):
                _try(fmt, method, is_rejected=True)

        wb.close()
        return records

    # ── B2B ───────────────────────────────────────────────────────────────────

    def _xl_b2b(
        self,
        ws: Any,
        supply_type: SupplyType = SupplyType.B2B,
        is_rejected: bool = False,
    ) -> list[InvoiceRecord]:
        col = _COL_B2B
        data_row = _find_data_start(ws, gstin_col=col['gstin'])
        records = []
        # Rule 37A ITC-reversal rows force itc_available=False — the credit must be
        # reversed, never claimed (GST_Reconciliation_Logic Ch 2.2, sheet table line 96).
        is_reversal = supply_type == SupplyType.ITC_REVERSAL
        for row in ws.iter_rows(min_row=data_row, values_only=True):
            gstin = _cell_str(row, col['gstin']).upper()
            if not _GSTIN_RE.match(gstin):
                continue
            itcavl = 'N' if (is_rejected or is_reversal) else _yes_no(_cell(row, col['itcavl']))
            blocked_reason = ('IMS_REJECTED' if is_rejected
                              else ('ITC_REVERSAL_37A' if is_reversal else None))
            filing_dt = normalise_date(_excel_date_str(_cell(row, col['filing_date'])))
            try:
                rec = self._build_record(
                    supply_type=supply_type,
                    supplier_gstin=gstin,
                    invoice_number=_cell_str(row, col['inv_num']),
                    invoice_date_raw=_excel_date_str(_cell(row, col['inv_date'])),
                    taxable_value=_dec(_cell(row, col['taxable'])),
                    igst=_dec(_cell(row, col['igst'])),
                    cgst=_dec(_cell(row, col['cgst'])),
                    sgst=_dec(_cell(row, col['sgst'])),
                    cess=_dec(_cell(row, col['cess'])),
                    gst_rate=Decimal('0'),
                    itcavl=itcavl,
                    elgblitc=None,
                    rchrg=_yes_no(_cell(row, col['rchrg'])),
                    diffprcnt=None,
                    filing_date=filing_dt,
                    itc_blocked_reason=blocked_reason,
                    vendor_name=_cell_str(row, col['name']) or None,
                )
                records.append(rec)
            except GSTR2BParseError:
                continue
        return records

    # ── B2BA ──────────────────────────────────────────────────────────────────

    def _xl_b2ba(
        self,
        ws: Any,
        supply_type: SupplyType = SupplyType.B2BA,
        is_rejected: bool = False,
    ) -> list[InvoiceRecord]:
        col = _COL_B2BA
        data_row = _find_data_start(ws, gstin_col=col['gstin'], default_row=8)
        records = []
        # ITC-reversal amendments force itc_available=False (Ch 2.2, line 96).
        is_reversal = supply_type == SupplyType.ITC_REVERSAL
        for row in ws.iter_rows(min_row=data_row, values_only=True):
            gstin = _cell_str(row, col['gstin']).upper()
            if not _GSTIN_RE.match(gstin):
                continue
            blocked_reason = ('IMS_REJECTED' if is_rejected
                              else ('ITC_REVERSAL_37A' if is_reversal else None))
            try:
                rec = self._build_record(
                    supply_type=supply_type,
                    supplier_gstin=gstin,
                    invoice_number=_cell_str(row, col['inv_num']),
                    invoice_date_raw=_excel_date_str(_cell(row, col['inv_date'])),
                    taxable_value=_dec(_cell(row, col['taxable'])),
                    igst=_dec(_cell(row, col['igst'])),
                    cgst=_dec(_cell(row, col['cgst'])),
                    sgst=_dec(_cell(row, col['sgst'])),
                    cess=_dec(_cell(row, col['cess'])),
                    gst_rate=Decimal('0'),
                    itcavl='N' if (is_rejected or is_reversal) else 'Y',
                    elgblitc=None,
                    rchrg=_yes_no(_cell(row, col['rchrg'])),
                    diffprcnt=None,
                    filing_date=None,
                    itc_blocked_reason=blocked_reason,
                    vendor_name=_cell_str(row, col['name']) or None,
                )
                records.append(rec)
            except GSTR2BParseError:
                continue
        return records

    # ── B2B-CDNR ─────────────────────────────────────────────────────────────

    def _xl_cdnr(self, ws: Any, is_rejected: bool = False) -> list[InvoiceRecord]:
        col = _COL_CDNR
        data_row = _find_data_start(ws, gstin_col=col['gstin'])
        records = []
        for row in ws.iter_rows(min_row=data_row, values_only=True):
            gstin = _cell_str(row, col['gstin']).upper()
            if not _GSTIN_RE.match(gstin):
                continue
            itc_reduced = _yes_no(_cell(row, col['itc_reduced'])) == 'Y'
            # Credit note (itc_reduced=Y) reverses ITC — mark unavailable
            itcavl = 'N' if (is_rejected or itc_reduced) else 'Y'
            blocked = ('IMS_REJECTED' if is_rejected
                       else ('CREDIT_NOTE' if itc_reduced else None))
            try:
                rec = self._build_record(
                    supply_type=SupplyType.CDNR,
                    supplier_gstin=gstin,
                    invoice_number=_cell_str(row, col['note_num']),
                    invoice_date_raw=_excel_date_str(_cell(row, col['note_date'])),
                    taxable_value=_dec(_cell(row, col['taxable'])),
                    igst=_dec(_cell(row, col['igst'])),
                    cgst=_dec(_cell(row, col['cgst'])),
                    sgst=_dec(_cell(row, col['sgst'])),
                    cess=_dec(_cell(row, col['cess'])),
                    gst_rate=Decimal('0'),
                    itcavl=itcavl,
                    elgblitc=None,
                    rchrg=_yes_no(_cell(row, col['rchrg'])),
                    diffprcnt=None,
                    filing_date=None,
                    itc_blocked_reason=blocked,
                    vendor_name=_cell_str(row, col['name']) or None,
                )
                records.append(rec)
            except GSTR2BParseError:
                continue
        return records

    # ── B2B-CDNRA ────────────────────────────────────────────────────────────

    def _xl_cdnra(self, ws: Any, is_rejected: bool = False) -> list[InvoiceRecord]:
        col = _COL_CDNRA
        data_row = _find_data_start(ws, gstin_col=col['gstin'], default_row=8)  # GSTIN at col 3
        records = []
        for row in ws.iter_rows(min_row=data_row, values_only=True):
            gstin = _cell_str(row, col['gstin']).upper()
            if not _GSTIN_RE.match(gstin):
                continue
            try:
                rec = self._build_record(
                    supply_type=SupplyType.CDNA,
                    supplier_gstin=gstin,
                    invoice_number=_cell_str(row, col['note_num']),
                    invoice_date_raw=_excel_date_str(_cell(row, col['note_date'])),
                    taxable_value=_dec(_cell(row, col['taxable'])),
                    igst=_dec(_cell(row, col['igst'])),
                    cgst=_dec(_cell(row, col['cgst'])),
                    sgst=_dec(_cell(row, col['sgst'])),
                    cess=_dec(_cell(row, col['cess'])),
                    gst_rate=Decimal('0'),
                    itcavl='N' if is_rejected else 'N',  # amendments to credit notes also reduce ITC
                    elgblitc=None,
                    rchrg=_yes_no(_cell(row, col['rchrg'])),
                    diffprcnt=None,
                    filing_date=None,
                    itc_blocked_reason='IMS_REJECTED' if is_rejected else None,
                    vendor_name=_cell_str(row, col['name']) or None,
                )
                records.append(rec)
            except GSTR2BParseError:
                continue
        return records

    # ── B2B-DNR ──────────────────────────────────────────────────────────────

    def _xl_dnr(self, ws: Any) -> list[InvoiceRecord]:
        col = _COL_DNR
        data_row = _find_data_start(ws, gstin_col=col['gstin'])
        records = []
        for row in ws.iter_rows(min_row=data_row, values_only=True):
            gstin = _cell_str(row, col['gstin']).upper()
            if not _GSTIN_RE.match(gstin):
                continue
            filing_dt = normalise_date(_excel_date_str(_cell(row, col['filing_date'])))
            try:
                rec = self._build_record(
                    supply_type=SupplyType.DNR,
                    supplier_gstin=gstin,
                    invoice_number=_cell_str(row, col['note_num']),
                    invoice_date_raw=_excel_date_str(_cell(row, col['note_date'])),
                    taxable_value=_dec(_cell(row, col['taxable'])),
                    igst=_dec(_cell(row, col['igst'])),
                    cgst=_dec(_cell(row, col['cgst'])),
                    sgst=_dec(_cell(row, col['sgst'])),
                    cess=_dec(_cell(row, col['cess'])),
                    gst_rate=Decimal('0'),
                    itcavl='Y',
                    elgblitc=None,
                    rchrg=_yes_no(_cell(row, col['rchrg'])),
                    diffprcnt=None,
                    filing_date=filing_dt,
                    itc_blocked_reason=None,
                    vendor_name=_cell_str(row, col['name']) or None,
                )
                records.append(rec)
            except GSTR2BParseError:
                continue
        return records

    # ── B2B-DNRA ─────────────────────────────────────────────────────────────

    def _xl_dnra(self, ws: Any) -> list[InvoiceRecord]:
        col = _COL_DNRA
        data_row = _find_data_start(ws, gstin_col=col['gstin'], default_row=8)
        records = []
        for row in ws.iter_rows(min_row=data_row, values_only=True):
            gstin = _cell_str(row, col['gstin']).upper()
            if not _GSTIN_RE.match(gstin):
                continue
            try:
                rec = self._build_record(
                    supply_type=SupplyType.DNR,
                    supplier_gstin=gstin,
                    invoice_number=_cell_str(row, col['note_num']),
                    invoice_date_raw=_excel_date_str(_cell(row, col['note_date'])),
                    taxable_value=_dec(_cell(row, col['taxable'])),
                    igst=_dec(_cell(row, col['igst'])),
                    cgst=_dec(_cell(row, col['cgst'])),
                    sgst=_dec(_cell(row, col['sgst'])),
                    cess=_dec(_cell(row, col['cess'])),
                    gst_rate=Decimal('0'),
                    itcavl='Y',
                    elgblitc=None,
                    rchrg=_yes_no(_cell(row, col['rchrg'])),
                    diffprcnt=None,
                    filing_date=None,
                    itc_blocked_reason=None,
                    vendor_name=_cell_str(row, col['name']) or None,
                )
                records.append(rec)
            except GSTR2BParseError:
                continue
        return records

    # ── ECO ───────────────────────────────────────────────────────────────────

    def _xl_eco(self, ws: Any, is_rejected: bool = False) -> list[InvoiceRecord]:
        col = _COL_ECO
        data_row = _find_data_start(ws, gstin_col=col['gstin'])
        records = []
        for row in ws.iter_rows(min_row=data_row, values_only=True):
            gstin = _cell_str(row, col['gstin']).upper()
            if not _GSTIN_RE.match(gstin):
                continue
            itcavl = 'N' if is_rejected else _yes_no(_cell(row, col['itcavl']))
            filing_dt = normalise_date(_excel_date_str(_cell(row, col['filing_date'])))
            try:
                rec = self._build_record(
                    supply_type=SupplyType.ECO,
                    supplier_gstin=gstin,
                    invoice_number=_cell_str(row, col['doc_num']),
                    invoice_date_raw=_excel_date_str(_cell(row, col['doc_date'])),
                    taxable_value=_dec(_cell(row, col['taxable'])),
                    igst=_dec(_cell(row, col['igst'])),
                    cgst=_dec(_cell(row, col['cgst'])),
                    sgst=_dec(_cell(row, col['sgst'])),
                    cess=_dec(_cell(row, col['cess'])),
                    gst_rate=Decimal('0'),
                    itcavl=itcavl,
                    elgblitc=None,
                    rchrg='N',  # no RC column in ECO sheet
                    diffprcnt=None,
                    filing_date=filing_dt,
                    itc_blocked_reason='IMS_REJECTED' if is_rejected else None,
                    vendor_name=_cell_str(row, col['name']) or None,
                )
                records.append(rec)
            except GSTR2BParseError:
                continue
        return records

    # ── ECOA ──────────────────────────────────────────────────────────────────

    def _xl_ecoa(self, ws: Any, is_rejected: bool = False) -> list[InvoiceRecord]:
        col = _COL_ECOA
        data_row = _find_data_start(ws, gstin_col=col['gstin'], default_row=8)
        records = []
        for row in ws.iter_rows(min_row=data_row, values_only=True):
            gstin = _cell_str(row, col['gstin']).upper()
            if not _GSTIN_RE.match(gstin):
                continue
            try:
                rec = self._build_record(
                    supply_type=SupplyType.ECO,
                    supplier_gstin=gstin,
                    invoice_number=_cell_str(row, col['doc_num']),
                    invoice_date_raw=_excel_date_str(_cell(row, col['doc_date'])),
                    taxable_value=_dec(_cell(row, col['taxable'])),
                    igst=_dec(_cell(row, col['igst'])),
                    cgst=_dec(_cell(row, col['cgst'])),
                    sgst=_dec(_cell(row, col['sgst'])),
                    cess=_dec(_cell(row, col['cess'])),
                    gst_rate=Decimal('0'),
                    itcavl='N' if is_rejected else 'Y',
                    elgblitc=None,
                    rchrg='N',
                    diffprcnt=None,
                    filing_date=None,
                    itc_blocked_reason='IMS_REJECTED' if is_rejected else None,
                    vendor_name=_cell_str(row, col['name']) or None,
                )
                records.append(rec)
            except GSTR2BParseError:
                continue
        return records

    # ── ISD ───────────────────────────────────────────────────────────────────

    def _xl_isd(self, ws: Any, is_rejected: bool = False) -> list[InvoiceRecord]:
        col = _COL_ISD
        data_row = _find_data_start(ws, gstin_col=col['gstin'])
        records = []
        for row in ws.iter_rows(min_row=data_row, values_only=True):
            gstin = _cell_str(row, col['gstin']).upper()
            if not _GSTIN_RE.match(gstin):
                continue
            doc_num = _cell_str(row, col['doc_num'])
            doc_date = _excel_date_str(_cell(row, col['doc_date']))
            filing_dt = normalise_date(_excel_date_str(_cell(row, col['filing_date'])))
            igst = _dec(_cell(row, col['igst']))
            cgst = _dec(_cell(row, col['cgst']))
            sgst = _dec(_cell(row, col['sgst']))
            cess = _dec(_cell(row, col['cess']))
            total_tax = igst + cgst + sgst + cess

            invoice_date = normalise_date(doc_date)
            if invoice_date is None:
                continue

            eligibility = _cell_str(row, col['eligibility']).upper()
            is_eligible = bool(eligibility) and 'INELIGIBLE' not in eligibility
            itc_eligible = total_tax if (is_eligible and not is_rejected) else Decimal('0')
            blocked = ('IMS_REJECTED' if is_rejected
                       else ('ISD_INELIGIBLE' if not is_eligible else None))

            rk = self._make_key('ISD', gstin, doc_num)
            records.append(InvoiceRecord(
                source='gstr2b',
                vendor_gstin=gstin,
                invoice_number=doc_num,
                invoice_date=invoice_date,
                supply_type=SupplyType.ISD,
                taxable_value=Decimal('0'),
                igst=igst, cgst=cgst, sgst=sgst, cess=cess,
                total_tax=total_tax,
                total_value=total_tax,
                gst_rate=Decimal('0'),
                itc_available=is_eligible and not is_rejected,
                itc_eligible_amount=itc_eligible,
                is_reverse_charge=False,
                itc_blocked_reason=blocked,
                filing_date=filing_dt,
                vendor_name=_cell_str(row, col['name']) or None,
                raw_source_key=rk,
            ))
        return records

    # ── ISDA ──────────────────────────────────────────────────────────────────

    def _xl_isda(self, ws: Any, is_rejected: bool = False) -> list[InvoiceRecord]:
        col = _COL_ISDA
        data_row = _find_data_start(ws, gstin_col=col['gstin'], default_row=8)  # GSTIN at col 3
        records = []
        for row in ws.iter_rows(min_row=data_row, values_only=True):
            gstin = _cell_str(row, col['gstin']).upper()
            if not _GSTIN_RE.match(gstin):
                continue
            doc_num = _cell_str(row, col['doc_num'])
            doc_date = _excel_date_str(_cell(row, col['doc_date']))
            igst = _dec(_cell(row, col['igst']))
            cgst = _dec(_cell(row, col['cgst']))
            sgst = _dec(_cell(row, col['sgst']))
            cess = _dec(_cell(row, col['cess']))
            total_tax = igst + cgst + sgst + cess

            invoice_date = normalise_date(doc_date)
            if invoice_date is None:
                continue

            eligibility = _cell_str(row, col['eligibility']).upper()
            is_eligible = bool(eligibility) and 'INELIGIBLE' not in eligibility
            itc_eligible = total_tax if (is_eligible and not is_rejected) else Decimal('0')
            blocked = ('IMS_REJECTED' if is_rejected
                       else ('ISD_INELIGIBLE' if not is_eligible else None))

            filing_dt = normalise_date(_excel_date_str(_cell(row, col['filing_date'])))
            rk = self._make_key('ISDA', gstin, doc_num)
            records.append(InvoiceRecord(
                source='gstr2b',
                vendor_gstin=gstin,
                invoice_number=doc_num,
                invoice_date=invoice_date,
                supply_type=SupplyType.ISD,
                taxable_value=Decimal('0'),
                igst=igst, cgst=cgst, sgst=sgst, cess=cess,
                total_tax=total_tax,
                total_value=total_tax,
                gst_rate=Decimal('0'),
                itc_available=is_eligible and not is_rejected,
                itc_eligible_amount=itc_eligible,
                is_reverse_charge=False,
                itc_blocked_reason=blocked,
                filing_date=filing_dt,
                vendor_name=_cell_str(row, col['name']) or None,
                raw_source_key=rk,
            ))
        return records

    # ── IMPG ──────────────────────────────────────────────────────────────────

    def _xl_impg(self, ws: Any, supply_type: SupplyType = SupplyType.IMPG) -> list[InvoiceRecord]:
        col = _COL_IMPG
        records = []
        # IMPG has no GSTIN col — use row 7 default and filter by parseable date
        for row in ws.iter_rows(min_row=7, values_only=True):
            boe_num = _cell_str(row, col['boe_num'])
            if not boe_num:
                continue
            boe_date = _excel_date_str(_cell(row, col['boe_date']))
            invoice_date = normalise_date(boe_date)
            if invoice_date is None:
                continue
            port_code = _cell_str(row, col['port_code']) or 'UNKNOWN'
            taxable = _dec(_cell(row, col['taxable']))
            igst = _dec(_cell(row, col['igst']))
            cess = _dec(_cell(row, col['cess']))
            supplier_gstin = f'IMPORT_{port_code}'
            rk = self._make_key('IMPG', supplier_gstin, boe_num)
            records.append(InvoiceRecord(
                source='gstr2b',
                vendor_gstin=supplier_gstin,
                invoice_number=boe_num,
                invoice_date=invoice_date,
                supply_type=supply_type,
                taxable_value=taxable,
                igst=igst, cgst=Decimal('0'), sgst=Decimal('0'), cess=cess,
                total_tax=igst + cess,
                total_value=taxable + igst + cess,
                gst_rate=Decimal('0'),
                itc_available=True,
                itc_eligible_amount=igst,
                is_reverse_charge=False,
                filing_date=None,
                raw_source_key=rk,
            ))
        return records

    # ── IMPGA ─────────────────────────────────────────────────────────────────

    def _xl_impga(self, ws: Any) -> list[InvoiceRecord]:
        col = _COL_IMPGA
        records = []
        for row in ws.iter_rows(min_row=8, values_only=True):
            boe_num = _cell_str(row, col['boe_num'])
            if not boe_num:
                continue
            boe_date = _excel_date_str(_cell(row, col['boe_date']))
            invoice_date = normalise_date(boe_date)
            if invoice_date is None:
                continue
            port_code = _cell_str(row, col['port_code']) or 'UNKNOWN'
            taxable = _dec(_cell(row, col['taxable']))
            igst = _dec(_cell(row, col['igst']))
            cess = _dec(_cell(row, col['cess']))
            supplier_gstin = f'IMPORT_{port_code}'
            rk = self._make_key('IMPGA', supplier_gstin, boe_num)
            records.append(InvoiceRecord(
                source='gstr2b',
                vendor_gstin=supplier_gstin,
                invoice_number=boe_num,
                invoice_date=invoice_date,
                supply_type=SupplyType.IMPG,
                taxable_value=taxable,
                igst=igst, cgst=Decimal('0'), sgst=Decimal('0'), cess=cess,
                total_tax=igst + cess,
                total_value=taxable + igst + cess,
                gst_rate=Decimal('0'),
                itc_available=True,
                itc_eligible_amount=igst,
                is_reverse_charge=False,
                filing_date=None,
                raw_source_key=rk,
            ))
        return records

    # ── IMPGSEZ ───────────────────────────────────────────────────────────────

    def _xl_impgsez(self, ws: Any, supply_type: SupplyType = SupplyType.IMPGSEZ) -> list[InvoiceRecord]:
        col = _COL_IMPGSEZ
        data_row = _find_data_start(ws, gstin_col=col['gstin'])
        records = []
        for row in ws.iter_rows(min_row=data_row, values_only=True):
            gstin = _cell_str(row, col['gstin']).upper()
            if not _GSTIN_RE.match(gstin):
                continue
            boe_num = _cell_str(row, col['boe_num'])
            boe_date = _excel_date_str(_cell(row, col['boe_date']))
            invoice_date = normalise_date(boe_date)
            if invoice_date is None:
                continue
            port_code = _cell_str(row, col['port_code']) or 'UNKNOWN'
            taxable = _dec(_cell(row, col['taxable']))
            igst = _dec(_cell(row, col['igst']))
            cess = _dec(_cell(row, col['cess']))
            rk = self._make_key('IMPGSEZ', gstin, boe_num)
            records.append(InvoiceRecord(
                source='gstr2b',
                vendor_gstin=gstin,
                invoice_number=boe_num,
                invoice_date=invoice_date,
                supply_type=supply_type,
                taxable_value=taxable,
                igst=igst, cgst=Decimal('0'), sgst=Decimal('0'), cess=cess,
                total_tax=igst + cess,
                total_value=taxable + igst + cess,
                gst_rate=Decimal('0'),
                itc_available=True,
                itc_eligible_amount=igst,
                is_reverse_charge=False,
                filing_date=None,
                vendor_name=_cell_str(row, col['name']) or None,
                raw_source_key=rk,
            ))
        return records

    # ── IMPGSEZA ──────────────────────────────────────────────────────────────

    def _xl_impgseza(self, ws: Any) -> list[InvoiceRecord]:
        col = _COL_IMPGSEZA
        data_row = _find_data_start(ws, gstin_col=col['gstin'], default_row=8)
        records = []
        for row in ws.iter_rows(min_row=data_row, values_only=True):
            gstin = _cell_str(row, col['gstin']).upper()
            if not _GSTIN_RE.match(gstin):
                continue
            boe_num = _cell_str(row, col['boe_num'])
            boe_date = _excel_date_str(_cell(row, col['boe_date']))
            invoice_date = normalise_date(boe_date)
            if invoice_date is None:
                continue
            port_code = _cell_str(row, col['port_code']) or 'UNKNOWN'
            taxable = _dec(_cell(row, col['taxable']))
            igst = _dec(_cell(row, col['igst']))
            cess = _dec(_cell(row, col['cess']))
            rk = self._make_key('IMPGSEZA', gstin, boe_num)
            records.append(InvoiceRecord(
                source='gstr2b',
                vendor_gstin=gstin,
                invoice_number=boe_num,
                invoice_date=invoice_date,
                supply_type=SupplyType.IMPGSEZ,
                taxable_value=taxable,
                igst=igst, cgst=Decimal('0'), sgst=Decimal('0'), cess=cess,
                total_tax=igst + cess,
                total_value=taxable + igst + cess,
                gst_rate=Decimal('0'),
                itc_available=True,
                itc_eligible_amount=igst,
                is_reverse_charge=False,
                filing_date=None,
                vendor_name=_cell_str(row, col['name']) or None,
                raw_source_key=rk,
            ))
        return records

    # ── Key generation ────────────────────────────────────────────────────────

    def _make_key(self, supply_type: str, supplier_gstin: str, invoice_number: str) -> str:
        parts = ['raw', self._tenant_id, self._job_id, supply_type, supplier_gstin, invoice_number]
        return ':'.join(p.replace(':', '_') for p in parts)

    # ── Common record builder ─────────────────────────────────────────────────

    def _sum_itm_det(self, itms: list[dict], field: str) -> Decimal:
        return sum((_dec(i.get('itm_det', {}).get(field)) for i in itms), Decimal('0'))

    def _build_record(
        self,
        *,
        supply_type: SupplyType,
        supplier_gstin: str,
        invoice_number: str,
        invoice_date_raw: str,
        taxable_value: Decimal,
        igst: Decimal,
        cgst: Decimal,
        sgst: Decimal,
        cess: Decimal,
        gst_rate: Decimal,
        itcavl: Any,
        elgblitc: Any,
        rchrg: Any,
        diffprcnt: Any,
        raw_key_suffix: Optional[str] = None,
        filing_date: Optional[_date] = None,
        itc_blocked_reason: Optional[str] = None,
        vendor_name: Optional[str] = None,
    ) -> InvoiceRecord:
        invoice_date = normalise_date(invoice_date_raw)
        if invoice_date is None:
            raise GSTR2BParseError(
                ErrorCode.GSTR2B_PARSE_FAILED,
                f'Cannot parse invoice date: {invoice_date_raw!r} for {invoice_number}',
            )
        total_tax = igst + cgst + sgst + cess
        total_value = taxable_value + total_tax
        available = _itc_available(itcavl)
        # elgblitc is only populated in JSON exports; Excel portal downloads always omit it.
        # Fall back to total_tax when ITC is available (the portal-confirmed standard assumption).
        itc_eligible = _dec(elgblitc) if elgblitc is not None else (total_tax if available else Decimal('0'))
        rk = self._make_key(supply_type.value, supplier_gstin, raw_key_suffix or invoice_number)
        return InvoiceRecord(
            source='gstr2b',
            vendor_gstin=supplier_gstin,
            invoice_number=invoice_number,
            invoice_date=invoice_date,
            supply_type=supply_type,
            taxable_value=taxable_value,
            igst=igst, cgst=cgst, sgst=sgst, cess=cess,
            total_tax=total_tax,
            total_value=total_value,
            gst_rate=gst_rate,
            itc_available=available,
            itc_eligible_amount=itc_eligible,
            is_reverse_charge=_is_reverse_charge(rchrg),
            diff_percent=_dec(diffprcnt) if diffprcnt is not None else None,
            itc_blocked_reason=itc_blocked_reason,
            filing_date=filing_date,
            vendor_name=vendor_name or None,
            raw_source_key=rk,
        )

    # ── JSON parsing ──────────────────────────────────────────────────────────

    def _parse_json(self, file_path: Path) -> list[InvoiceRecord]:
        try:
            raw_text = file_path.read_text(encoding='utf-8-sig')
            root: dict = json.loads(raw_text)
        except (OSError, json.JSONDecodeError) as exc:
            raise GSTR2BParseError(ErrorCode.GSTR2B_PARSE_FAILED, str(exc)) from exc

        if not isinstance(root, dict):
            raise GSTR2BParseError(
                ErrorCode.GSTR2B_PARSE_FAILED, 'GSTR-2B JSON root must be an object'
            )

        version = _detect_schema_version(root)
        doc = _get_doc_section(root, version)

        records: list[InvoiceRecord] = []
        records.extend(self._parse_b2b(doc.get('b2b') or []))
        records.extend(self._parse_b2ba(doc.get('b2ba') or []))
        records.extend(self._parse_cdnr(doc.get('cdnr') or []))
        records.extend(self._parse_cdna(doc.get('cdna') or []))
        records.extend(self._parse_isd(doc.get('isd') or []))
        records.extend(self._parse_impg(doc.get('impg') or []))
        records.extend(self._parse_impgsez(doc.get('impgsez') or []))
        return records

    # ── B2B (JSON) ────────────────────────────────────────────────────────────

    def _parse_b2b(self, suppliers: list[dict]) -> list[InvoiceRecord]:
        records = []
        for supplier in suppliers:
            gstin = supplier.get('ctin', '')
            for inv in supplier.get('inv') or []:
                itms = inv.get('itms') or []
                records.append(self._build_record(
                    supply_type=SupplyType.B2B,
                    supplier_gstin=gstin,
                    invoice_number=inv.get('inum', ''),
                    invoice_date_raw=inv.get('dt', ''),
                    taxable_value=self._sum_itm_det(itms, 'txval'),
                    igst=self._sum_itm_det(itms, 'igst'),
                    cgst=self._sum_itm_det(itms, 'cgst'),
                    sgst=self._sum_itm_det(itms, 'sgst'),
                    cess=self._sum_itm_det(itms, 'cess'),
                    gst_rate=_dec(itms[0].get('itm_det', {}).get('rt')) if itms else Decimal('0'),
                    itcavl=inv.get('itcavl', 'N'),
                    elgblitc=inv.get('elgblitc'),
                    rchrg=inv.get('rchrg', 'N'),
                    diffprcnt=inv.get('diffprcnt'),
                ))
        return records

    # ── B2BA (JSON) ───────────────────────────────────────────────────────────

    def _parse_b2ba(self, suppliers: list[dict]) -> list[InvoiceRecord]:
        records = []
        for supplier in suppliers:
            gstin = supplier.get('ctin', '')
            for inv in supplier.get('inv') or []:
                itms = inv.get('itms') or []
                records.append(self._build_record(
                    supply_type=SupplyType.B2BA,
                    supplier_gstin=gstin,
                    invoice_number=inv.get('inum', ''),
                    invoice_date_raw=inv.get('dt', ''),
                    taxable_value=self._sum_itm_det(itms, 'txval'),
                    igst=self._sum_itm_det(itms, 'igst'),
                    cgst=self._sum_itm_det(itms, 'cgst'),
                    sgst=self._sum_itm_det(itms, 'sgst'),
                    cess=self._sum_itm_det(itms, 'cess'),
                    gst_rate=_dec(itms[0].get('itm_det', {}).get('rt')) if itms else Decimal('0'),
                    itcavl=inv.get('itcavl', 'N'),
                    elgblitc=inv.get('elgblitc'),
                    rchrg=inv.get('rchrg', 'N'),
                    diffprcnt=inv.get('diffprcnt'),
                ))
        return records

    # ── CDNR (JSON) ───────────────────────────────────────────────────────────

    def _parse_cdnr(self, suppliers: list[dict]) -> list[InvoiceRecord]:
        records = []
        for supplier in suppliers:
            gstin = supplier.get('ctin', '')
            for nt in supplier.get('nt') or []:
                itms = nt.get('itms') or []
                # typ='C' → credit note (CDNR), typ='D' → debit note (DNR) — Logic Ch 3.5
                typ = nt.get('typ', 'C')
                supply_type = SupplyType.CDNR if typ == 'C' else SupplyType.DNR
                records.append(self._build_record(
                    supply_type=supply_type,
                    supplier_gstin=gstin,
                    invoice_number=nt.get('ntnum', ''),
                    invoice_date_raw=nt.get('dt', ''),
                    taxable_value=self._sum_itm_det(itms, 'txval'),
                    igst=self._sum_itm_det(itms, 'igst'),
                    cgst=self._sum_itm_det(itms, 'cgst'),
                    sgst=self._sum_itm_det(itms, 'sgst'),
                    cess=self._sum_itm_det(itms, 'cess'),
                    gst_rate=_dec(itms[0].get('itm_det', {}).get('rt')) if itms else Decimal('0'),
                    itcavl=nt.get('itcavl', 'N'),
                    elgblitc=nt.get('elgblitc'),
                    rchrg=nt.get('rchrg', 'N'),
                    diffprcnt=nt.get('diffprcnt'),
                ))
        return records

    # ── CDNA (JSON) ───────────────────────────────────────────────────────────

    def _parse_cdna(self, suppliers: list[dict]) -> list[InvoiceRecord]:
        records = []
        for supplier in suppliers:
            gstin = supplier.get('ctin', '')
            for nt in supplier.get('nt') or []:
                itms = nt.get('itms') or []
                records.append(self._build_record(
                    supply_type=SupplyType.CDNA,
                    supplier_gstin=gstin,
                    invoice_number=nt.get('ntnum', ''),
                    invoice_date_raw=nt.get('dt', ''),
                    taxable_value=self._sum_itm_det(itms, 'txval'),
                    igst=self._sum_itm_det(itms, 'igst'),
                    cgst=self._sum_itm_det(itms, 'cgst'),
                    sgst=self._sum_itm_det(itms, 'sgst'),
                    cess=self._sum_itm_det(itms, 'cess'),
                    gst_rate=_dec(itms[0].get('itm_det', {}).get('rt')) if itms else Decimal('0'),
                    itcavl=nt.get('itcavl', 'N'),
                    elgblitc=nt.get('elgblitc'),
                    rchrg=nt.get('rchrg', 'N'),
                    diffprcnt=nt.get('diffprcnt'),
                ))
        return records

    # ── ISD (JSON) ────────────────────────────────────────────────────────────

    def _parse_isd(self, distributors: list[dict]) -> list[InvoiceRecord]:
        records = []
        for dist in distributors:
            gstin = dist.get('isd', '')
            for doc in dist.get('docdet') or []:
                igst = _dec(doc.get('igst'))
                cgst = _dec(doc.get('cgst'))
                sgst = _dec(doc.get('sgst'))
                cess = _dec(doc.get('cess'))
                total_tax = igst + cgst + sgst + cess
                elg_igst = _dec(doc.get('elisgst'))
                elg_cgst = _dec(doc.get('elicgst'))
                itc_eligible = elg_igst + elg_cgst

                invoice_date = normalise_date(doc.get('dt', ''))
                if invoice_date is None:
                    raise GSTR2BParseError(
                        ErrorCode.GSTR2B_PARSE_FAILED,
                        f'Cannot parse ISD document date: {doc.get("dt")!r}',
                    )
                rk = self._make_key('ISD', gstin, doc.get('docnum', ''))
                records.append(InvoiceRecord(
                    source='gstr2b',
                    vendor_gstin=gstin,
                    invoice_number=doc.get('docnum', ''),
                    invoice_date=invoice_date,
                    supply_type=SupplyType.ISD,
                    taxable_value=Decimal('0'),
                    igst=igst, cgst=cgst, sgst=sgst, cess=cess,
                    total_tax=total_tax,
                    total_value=total_tax,
                    gst_rate=Decimal('0'),
                    itc_available=itc_eligible > Decimal('0'),
                    itc_eligible_amount=itc_eligible,
                    is_reverse_charge=False,
                    raw_source_key=rk,
                ))
        return records

    # ── IMPG (JSON) ───────────────────────────────────────────────────────────

    def _parse_impg(self, entries: list[dict]) -> list[InvoiceRecord]:
        records = []
        for entry in entries:
            igst = _dec(entry.get('igst'))
            cess = _dec(entry.get('cess'))
            txval = _dec(entry.get('txval'))
            boe_num = str(entry.get('boe_num', ''))
            date_raw = entry.get('boe_dt') or entry.get('ref_date', '')
            invoice_date = normalise_date(date_raw)
            if invoice_date is None:
                raise GSTR2BParseError(
                    ErrorCode.GSTR2B_PARSE_FAILED,
                    f'Cannot parse IMPG BOE date: {date_raw!r}',
                )
            port = entry.get('port_code', 'UNKNOWN')
            supplier_gstin = f'IMPORT_{port}'
            rk = self._make_key('IMPG', supplier_gstin, boe_num)
            records.append(InvoiceRecord(
                source='gstr2b',
                vendor_gstin=supplier_gstin,
                invoice_number=boe_num,
                invoice_date=invoice_date,
                supply_type=SupplyType.IMPG,
                taxable_value=txval,
                igst=igst, cgst=Decimal('0'), sgst=Decimal('0'), cess=cess,
                total_tax=igst + cess,
                total_value=txval + igst + cess,
                gst_rate=Decimal('0'),
                itc_available=True,
                itc_eligible_amount=igst,
                is_reverse_charge=False,
                raw_source_key=rk,
            ))
        return records

    # ── IMPGSEZ (JSON) ────────────────────────────────────────────────────────

    def _parse_impgsez(self, suppliers: list[dict]) -> list[InvoiceRecord]:
        records = []
        for supplier in suppliers:
            gstin = supplier.get('ctin', '')
            for boe in supplier.get('boe') or []:
                igst = _dec(boe.get('igst'))
                cess = _dec(boe.get('cess'))
                txval = _dec(boe.get('txval'))
                boe_num = str(boe.get('boe_num', ''))
                invoice_date = normalise_date(boe.get('boe_dt', ''))
                if invoice_date is None:
                    raise GSTR2BParseError(
                        ErrorCode.GSTR2B_PARSE_FAILED,
                        f'Cannot parse IMPGSEZ BOE date: {boe.get("boe_dt")!r}',
                    )
                rk = self._make_key('IMPGSEZ', gstin, boe_num)
                records.append(InvoiceRecord(
                    source='gstr2b',
                    vendor_gstin=gstin,
                    invoice_number=boe_num,
                    invoice_date=invoice_date,
                    supply_type=SupplyType.IMPGSEZ,
                    taxable_value=txval,
                    igst=igst, cgst=Decimal('0'), sgst=Decimal('0'), cess=cess,
                    total_tax=igst + cess,
                    total_value=txval + igst + cess,
                    gst_rate=Decimal('0'),
                    itc_available=True,
                    itc_eligible_amount=igst,
                    is_reverse_charge=False,
                    raw_source_key=rk,
                ))
        return records
