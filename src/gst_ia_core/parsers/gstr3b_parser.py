from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from gst_ia_core.models.request import ErrorCode
from gst_ia_core.parsers.base import BaseParser


class GSTR3BParseError(ValueError):
    def __init__(self, code: ErrorCode, detail: str) -> None:
        super().__init__(detail)
        self.code = code


class GSTR3BData(BaseModel):
    gstin: str
    ret_period: str  # MMYYYY
    # Table 3.1 — outward taxable supplies
    outward_taxable_value: Decimal
    outward_igst: Decimal
    outward_cgst: Decimal
    outward_sgst: Decimal
    outward_cess: Decimal
    # Table 3.1 — zero-rated supplies
    zero_rated_taxable: Decimal
    zero_rated_igst: Decimal
    zero_rated_cess: Decimal
    # Table 3.1 — nil/exempt supplies
    nil_exempt_taxable: Decimal
    # Table 3.1 — inward RCM (supplier's outward perspective)
    inward_rcm_taxable: Decimal
    inward_rcm_igst: Decimal
    inward_rcm_cgst: Decimal
    inward_rcm_sgst: Decimal
    inward_rcm_cess: Decimal
    # Table 4 — ITC available (sum of all isrc_* keys)
    itc_igst: Decimal
    itc_cgst: Decimal
    itc_sgst: Decimal
    itc_cess: Decimal
    # Table 4 — ITC reversed
    itc_reversed_igst: Decimal
    itc_reversed_cgst: Decimal
    itc_reversed_sgst: Decimal
    itc_reversed_cess: Decimal
    # Net ITC = available - reversed
    net_itc_igst: Decimal
    net_itc_cgst: Decimal
    net_itc_sgst: Decimal
    net_itc_cess: Decimal


def _dec(value: Any, default: Decimal = Decimal('0')) -> Decimal:
    if value is None:
        return default
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return default


def _sum_itc_sources(sources: dict) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """Sum (iamt, camt, samt, csamt) across all itc_avl sub-keys."""
    iamt = camt = samt = csamt = Decimal('0')
    for entry in sources.values():
        if not isinstance(entry, dict):
            continue
        iamt  += _dec(entry.get('iamt'))
        camt  += _dec(entry.get('camt'))
        samt  += _dec(entry.get('samt'))
        csamt += _dec(entry.get('csamt'))
    return iamt, camt, samt, csamt


def _sum_itc_reversed(rev: dict) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """Sum (iamt, camt, samt, csamt) across itc_rev sub-keys."""
    iamt = camt = samt = csamt = Decimal('0')
    for entry in rev.values():
        if not isinstance(entry, dict):
            continue
        iamt  += _dec(entry.get('iamt'))
        camt  += _dec(entry.get('camt'))
        samt  += _dec(entry.get('samt'))
        csamt += _dec(entry.get('csamt'))
    return iamt, camt, samt, csamt


class GSTR3BParser(BaseParser):
    """Parse GSTR-3B JSON (official GSTN schema).

    Extracts outward supply totals (Table 3.1) and ITC (Table 4) for use
    in FILING_CONSISTENCY_CHECK against GSTR-1.
    """

    def parse(self, file_path: Path) -> list[GSTR3BData]:
        return [self.parse_gstr3b(file_path)]

    def parse_gstr3b(self, file_path: Path) -> GSTR3BData:
        fp = Path(file_path)
        if not fp.exists():
            raise GSTR3BParseError(
                ErrorCode.GSTR3B_PARSE_FAILED,
                f'File not found: {file_path}',
            )

        try:
            raw = fp.read_text(encoding='utf-8-sig')
            root: dict = json.loads(raw)
        except (OSError, json.JSONDecodeError) as exc:
            raise GSTR3BParseError(
                ErrorCode.GSTR3B_PARSE_FAILED,
                f'Cannot read GSTR-3B JSON: {exc}',
            ) from exc

        if not isinstance(root, dict) or 'gstin' not in root:
            raise GSTR3BParseError(
                ErrorCode.GSTR3B_PARSE_FAILED,
                'Missing required field "gstin" in GSTR-3B JSON',
            )

        gstin: str = root.get('gstin', '')
        ret_period: str = root.get('ret_period', '')

        sup = root.get('sup_details', {})

        osup_det = sup.get('osup_det', {})
        outward_tv   = _dec(osup_det.get('txval'))
        outward_igst = _dec(osup_det.get('iamt'))
        outward_cgst = _dec(osup_det.get('camt'))
        outward_sgst = _dec(osup_det.get('samt'))
        outward_cess = _dec(osup_det.get('csamt'))

        osup_zero = sup.get('osup_zero', {})
        zero_tv   = _dec(osup_zero.get('txval'))
        zero_igst = _dec(osup_zero.get('iamt'))
        zero_cess = _dec(osup_zero.get('csamt'))

        osup_nil = sup.get('osup_nil_exmp', {})
        nil_tv = _dec(osup_nil.get('txval'))

        isup_rev = sup.get('isup_rev', {})
        rcm_tv   = _dec(isup_rev.get('txval'))
        rcm_igst = _dec(isup_rev.get('iamt'))
        rcm_cgst = _dec(isup_rev.get('camt'))
        rcm_sgst = _dec(isup_rev.get('samt'))
        rcm_cess = _dec(isup_rev.get('csamt'))

        itc_elg = root.get('itc_elg', {})
        itc_avl = itc_elg.get('itc_avl', {})
        itc_rev = itc_elg.get('itc_rev', {})

        avl_i, avl_c, avl_s, avl_cs = _sum_itc_sources(itc_avl)
        rev_i, rev_c, rev_s, rev_cs  = _sum_itc_reversed(itc_rev)

        return GSTR3BData(
            gstin=gstin,
            ret_period=ret_period,
            outward_taxable_value=outward_tv,
            outward_igst=outward_igst,
            outward_cgst=outward_cgst,
            outward_sgst=outward_sgst,
            outward_cess=outward_cess,
            zero_rated_taxable=zero_tv,
            zero_rated_igst=zero_igst,
            zero_rated_cess=zero_cess,
            nil_exempt_taxable=nil_tv,
            inward_rcm_taxable=rcm_tv,
            inward_rcm_igst=rcm_igst,
            inward_rcm_cgst=rcm_cgst,
            inward_rcm_sgst=rcm_sgst,
            inward_rcm_cess=rcm_cess,
            itc_igst=avl_i,
            itc_cgst=avl_c,
            itc_sgst=avl_s,
            itc_cess=avl_cs,
            itc_reversed_igst=rev_i,
            itc_reversed_cgst=rev_c,
            itc_reversed_sgst=rev_s,
            itc_reversed_cess=rev_cs,
            net_itc_igst=avl_i - rev_i,
            net_itc_cgst=avl_c - rev_c,
            net_itc_sgst=avl_s - rev_s,
            net_itc_cess=avl_cs - rev_cs,
        )
