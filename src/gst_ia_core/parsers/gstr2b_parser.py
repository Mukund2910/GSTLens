from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Optional

from gst_ia_core.models.invoice import InvoiceRecord, SupplyType
from gst_ia_core.models.request import ErrorCode
from gst_ia_core.matching.normaliser import normalise_date
from gst_ia_core.parsers.base import BaseParser


class GSTR2BParseError(ValueError):
    """Raised when GSTR-2B JSON cannot be parsed."""

    def __init__(self, code: ErrorCode, detail: str) -> None:
        super().__init__(detail)
        self.code = code


def _dec(value: Any, default: Decimal = Decimal('0')) -> Decimal:
    """Safely convert a value to Decimal."""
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


def _detect_schema_version(root: dict) -> str:
    """Detect GSTR-2B schema version from JSON structure.

    v3: root has "data" key and data has "docdata" key
    v2: root has "data" key but data has supply-type keys directly
    v1: supply-type keys ("b2b", "cdnr", etc.) at root level
    """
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
    """Return the dict that contains the 7 supply-type arrays."""
    if version == 'v3':
        return root['data']['docdata']
    if version == 'v2':
        return root['data']
    return root  # v1


class GSTR2BParser(BaseParser):
    """Parse GSTR-2B JSON files (v1, v2, v3 schemas).

    Detects schema version automatically, extracts all 7 supply types,
    and maps all 4 ITC fields onto InvoiceRecord.

    raw_source_key format: raw:{tenant_id}:{job_id}:{supply_type}:{supplier_gstin}:{invoice_number}
    Actual Redis storage is performed by the Extractor node (Phase 11).
    """

    def __init__(self, tenant_id: str, job_id: str) -> None:
        self._tenant_id = tenant_id
        self._job_id = job_id

    def parse(self, file_path: Path) -> list[InvoiceRecord]:
        try:
            raw_text = Path(file_path).read_text(encoding='utf-8-sig')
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

    # ── key generation ────────────────────────────────────────────────────────

    def _make_key(self, supply_type: str, supplier_gstin: str, invoice_number: str) -> str:
        parts = [
            'raw',
            self._tenant_id,
            self._job_id,
            supply_type,
            supplier_gstin,
            invoice_number,
        ]
        return ':'.join(p.replace(':', '_') for p in parts)

    # ── common helpers ────────────────────────────────────────────────────────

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
    ) -> InvoiceRecord:
        invoice_date = normalise_date(invoice_date_raw)
        if invoice_date is None:
            raise GSTR2BParseError(
                ErrorCode.GSTR2B_PARSE_FAILED,
                f'Cannot parse invoice date: {invoice_date_raw!r} for {invoice_number}',
            )

        total_tax = igst + cgst + sgst + cess
        total_value = taxable_value + total_tax
        itc_eligible = _dec(elgblitc)
        available = _itc_available(itcavl)
        rk = self._make_key(
            supply_type.value,
            supplier_gstin,
            raw_key_suffix or invoice_number,
        )

        return InvoiceRecord(
            source='gstr2b',
            vendor_gstin=supplier_gstin,
            invoice_number=invoice_number,
            invoice_date=invoice_date,
            supply_type=supply_type,
            taxable_value=taxable_value,
            igst=igst,
            cgst=cgst,
            sgst=sgst,
            cess=cess,
            total_tax=total_tax,
            total_value=total_value,
            gst_rate=gst_rate,
            itc_available=available,
            itc_eligible_amount=itc_eligible,
            is_reverse_charge=_is_reverse_charge(rchrg),
            diff_percent=_dec(diffprcnt) if diffprcnt is not None else None,
            raw_source_key=rk,
        )

    # ── B2B ───────────────────────────────────────────────────────────────────

    def _parse_b2b(self, suppliers: list[dict]) -> list[InvoiceRecord]:
        records = []
        for supplier in suppliers:
            gstin = supplier.get('ctin', '')
            for inv in supplier.get('inv') or []:
                itms = inv.get('itms') or []
                records.append(
                    self._build_record(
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
                    )
                )
        return records

    # ── B2BA (amended B2B) ────────────────────────────────────────────────────

    def _parse_b2ba(self, suppliers: list[dict]) -> list[InvoiceRecord]:
        records = []
        for supplier in suppliers:
            gstin = supplier.get('ctin', '')
            for inv in supplier.get('inv') or []:
                itms = inv.get('itms') or []
                records.append(
                    self._build_record(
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
                    )
                )
        return records

    # ── CDNR (credit/debit notes) ─────────────────────────────────────────────

    def _parse_cdnr(self, suppliers: list[dict]) -> list[InvoiceRecord]:
        records = []
        for supplier in suppliers:
            gstin = supplier.get('ctin', '')
            for nt in supplier.get('nt') or []:
                itms = nt.get('itms') or []
                records.append(
                    self._build_record(
                        supply_type=SupplyType.CDNR,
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
                    )
                )
        return records

    # ── CDNA (amended credit/debit notes) ────────────────────────────────────

    def _parse_cdna(self, suppliers: list[dict]) -> list[InvoiceRecord]:
        records = []
        for supplier in suppliers:
            gstin = supplier.get('ctin', '')
            for nt in supplier.get('nt') or []:
                itms = nt.get('itms') or []
                records.append(
                    self._build_record(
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
                    )
                )
        return records

    # ── ISD (input service distributor) ──────────────────────────────────────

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
                records.append(
                    InvoiceRecord(
                        source='gstr2b',
                        vendor_gstin=gstin,
                        invoice_number=doc.get('docnum', ''),
                        invoice_date=invoice_date,
                        supply_type=SupplyType.ISD,
                        taxable_value=Decimal('0'),
                        igst=igst,
                        cgst=cgst,
                        sgst=sgst,
                        cess=cess,
                        total_tax=total_tax,
                        total_value=total_tax,
                        gst_rate=Decimal('0'),
                        itc_available=itc_eligible > Decimal('0'),
                        itc_eligible_amount=itc_eligible,
                        is_reverse_charge=False,
                        raw_source_key=rk,
                    )
                )
        return records

    # ── IMPG (import of goods via port/customs) ───────────────────────────────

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
            records.append(
                InvoiceRecord(
                    source='gstr2b',
                    vendor_gstin=supplier_gstin,
                    invoice_number=boe_num,
                    invoice_date=invoice_date,
                    supply_type=SupplyType.IMPG,
                    taxable_value=txval,
                    igst=igst,
                    cgst=Decimal('0'),
                    sgst=Decimal('0'),
                    cess=cess,
                    total_tax=igst + cess,
                    total_value=txval + igst + cess,
                    gst_rate=Decimal('0'),
                    itc_available=True,
                    itc_eligible_amount=igst,
                    is_reverse_charge=False,
                    raw_source_key=rk,
                )
            )
        return records

    # ── IMPGSEZ (import from SEZ units) ──────────────────────────────────────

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
                records.append(
                    InvoiceRecord(
                        source='gstr2b',
                        vendor_gstin=gstin,
                        invoice_number=boe_num,
                        invoice_date=invoice_date,
                        supply_type=SupplyType.IMPGSEZ,
                        taxable_value=txval,
                        igst=igst,
                        cgst=Decimal('0'),
                        sgst=Decimal('0'),
                        cess=cess,
                        total_tax=igst + cess,
                        total_value=txval + igst + cess,
                        gst_rate=Decimal('0'),
                        itc_available=True,
                        itc_eligible_amount=igst,
                        is_reverse_charge=False,
                        raw_source_key=rk,
                    )
                )
        return records
