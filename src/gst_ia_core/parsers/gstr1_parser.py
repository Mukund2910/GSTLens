from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel

from gst_ia_core.models.request import ErrorCode
from gst_ia_core.parsers.base import BaseParser


class GSTR1ParseError(ValueError):
    def __init__(self, code: ErrorCode, detail: str) -> None:
        super().__init__(detail)
        self.code = code


class GSTR1Data(BaseModel):
    gstin: str
    filing_period: str  # MMYYYY
    # B2B invoices (Table 4)
    b2b_taxable_value: Decimal
    b2b_igst: Decimal
    b2b_cgst: Decimal
    b2b_sgst: Decimal
    b2b_cess: Decimal
    b2b_invoice_count: int
    # B2BA amendments (Table 4A)
    b2ba_taxable_value: Decimal
    b2ba_igst: Decimal
    b2ba_cgst: Decimal
    b2ba_sgst: Decimal
    b2ba_cess: Decimal
    b2ba_invoice_count: int
    # CDNR credit/debit notes (Table 9B)
    cdnr_taxable_value: Decimal
    cdnr_igst: Decimal
    cdnr_cgst: Decimal
    cdnr_sgst: Decimal
    cdnr_cess: Decimal
    cdnr_count: int
    # CDNA amendments (Table 9C)
    cdna_taxable_value: Decimal
    cdna_igst: Decimal
    cdna_cgst: Decimal
    cdna_sgst: Decimal
    cdna_cess: Decimal
    cdna_count: int
    # Net outward: B2B + B2BA - CDNR - CDNA
    net_taxable_value: Decimal
    net_igst: Decimal
    net_cgst: Decimal
    net_sgst: Decimal
    net_cess: Decimal


def _dec(value: Any, default: Decimal = Decimal('0')) -> Decimal:
    if value is None:
        return default
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return default


def _sum_itms(itms: list[dict]) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal]:
    """Sum (txval, iamt, camt, samt, csamt) across all items in an invoice."""
    txval = iamt = camt = samt = csamt = Decimal('0')
    for itm in itms or []:
        det = itm.get('itm_det', {})
        txval += _dec(det.get('txval'))
        iamt  += _dec(det.get('iamt'))
        camt  += _dec(det.get('camt'))
        samt  += _dec(det.get('samt'))
        csamt += _dec(det.get('csamt'))
    return txval, iamt, camt, samt, csamt


def _parse_b2b_section(
    entries: list[dict],
    inv_key: str = 'inv',
) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal, int]:
    """Aggregate totals from a B2B or B2BA section."""
    txval = iamt = camt = samt = csamt = Decimal('0')
    count = 0
    for party in entries or []:
        for inv in party.get(inv_key, []):
            t, i, c, s, cs = _sum_itms(inv.get('itms', []))
            txval += t; iamt += i; camt += c; samt += s; csamt += cs
            count += 1
    return txval, iamt, camt, samt, csamt, count


def _parse_cdn_section(
    entries: list[dict],
    note_key: str = 'nt',
) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal, int]:
    """Aggregate totals from a CDNR or CDNA section."""
    txval = iamt = camt = samt = csamt = Decimal('0')
    count = 0
    for party in entries or []:
        for note in party.get(note_key, []):
            t, i, c, s, cs = _sum_itms(note.get('itms', []))
            txval += t; iamt += i; camt += c; samt += s; csamt += cs
            count += 1
    return txval, iamt, camt, samt, csamt, count


class GSTR1Parser(BaseParser):
    """Parse GSTR-1 JSON (official GSTN schema).

    Extracts B2B, B2BA, CDNR, CDNA supply totals for use in
    FILING_CONSISTENCY_CHECK against GSTR-3B.
    """

    def parse(self, file_path: Path) -> list[GSTR1Data]:
        return [self.parse_gstr1(file_path)]

    def parse_gstr1(self, file_path: Path) -> GSTR1Data:
        fp = Path(file_path)
        if not fp.exists():
            raise GSTR1ParseError(
                ErrorCode.GSTR1_PARSE_FAILED,
                f'File not found: {file_path}',
            )

        try:
            raw = fp.read_text(encoding='utf-8-sig')
            root: dict = json.loads(raw)
        except (OSError, json.JSONDecodeError) as exc:
            raise GSTR1ParseError(
                ErrorCode.GSTR1_PARSE_FAILED,
                f'Cannot read GSTR-1 JSON: {exc}',
            ) from exc

        if not isinstance(root, dict) or 'gstin' not in root:
            raise GSTR1ParseError(
                ErrorCode.GSTR1_PARSE_FAILED,
                'Missing required field "gstin" in GSTR-1 JSON',
            )

        gstin: str = root.get('gstin', '')
        filing_period: str = root.get('fp', '')

        b2b_tv, b2b_i, b2b_c, b2b_s, b2b_cs, b2b_cnt = _parse_b2b_section(
            root.get('b2b', [])
        )
        b2ba_tv, b2ba_i, b2ba_c, b2ba_s, b2ba_cs, b2ba_cnt = _parse_b2b_section(
            root.get('b2ba', [])
        )
        cdnr_tv, cdnr_i, cdnr_c, cdnr_s, cdnr_cs, cdnr_cnt = _parse_cdn_section(
            root.get('cdnr', [])
        )
        cdna_tv, cdna_i, cdna_c, cdna_s, cdna_cs, cdna_cnt = _parse_cdn_section(
            root.get('cdna', [])
        )

        net_tv = b2b_tv + b2ba_tv - cdnr_tv - cdna_tv
        net_i  = b2b_i  + b2ba_i  - cdnr_i  - cdna_i
        net_c  = b2b_c  + b2ba_c  - cdnr_c  - cdna_c
        net_s  = b2b_s  + b2ba_s  - cdnr_s  - cdna_s
        net_cs = b2b_cs + b2ba_cs - cdnr_cs - cdna_cs

        return GSTR1Data(
            gstin=gstin,
            filing_period=filing_period,
            b2b_taxable_value=b2b_tv,
            b2b_igst=b2b_i,
            b2b_cgst=b2b_c,
            b2b_sgst=b2b_s,
            b2b_cess=b2b_cs,
            b2b_invoice_count=b2b_cnt,
            b2ba_taxable_value=b2ba_tv,
            b2ba_igst=b2ba_i,
            b2ba_cgst=b2ba_c,
            b2ba_sgst=b2ba_s,
            b2ba_cess=b2ba_cs,
            b2ba_invoice_count=b2ba_cnt,
            cdnr_taxable_value=cdnr_tv,
            cdnr_igst=cdnr_i,
            cdnr_cgst=cdnr_c,
            cdnr_sgst=cdnr_s,
            cdnr_cess=cdnr_cs,
            cdnr_count=cdnr_cnt,
            cdna_taxable_value=cdna_tv,
            cdna_igst=cdna_i,
            cdna_cgst=cdna_c,
            cdna_sgst=cdna_s,
            cdna_cess=cdna_cs,
            cdna_count=cdna_cnt,
            net_taxable_value=net_tv,
            net_igst=net_i,
            net_cgst=net_c,
            net_sgst=net_s,
            net_cess=net_cs,
        )
