"""Tally MCP — fetches purchase register directly from Tally's local XML API.

Tally exposes an XML request/response API on port 9000 (localhost by default).
This MCP eliminates the manual Excel export step for CA firms using Tally.

The Tally XML API uses TDML (Tally Data Markup Language):
- Request:  POST http://localhost:9000 with XML body
- Response: XML document containing ledger/voucher data
"""
from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from decimal import Decimal
from typing import Any, Optional

logger = logging.getLogger(__name__)

DEFAULT_PORT = 9000
DEFAULT_HOST = 'localhost'

# XML request template for fetching purchase vouchers for a period
_PURCHASE_REGISTER_XML = """\
<ENVELOPE>
  <HEADER>
    <TALLYREQUEST>Export Data</TALLYREQUEST>
  </HEADER>
  <BODY>
    <EXPORTDATA>
      <REQUESTDESC>
        <REPORTNAME>Purchase Register</REPORTNAME>
        <STATICVARIABLES>
          <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
          <SVFROMDATE>{from_date}</SVFROMDATE>
          <SVTODATE>{to_date}</SVTODATE>
          <SVCURRENTCOMPANY>{company_name}</SVCURRENTCOMPANY>
        </STATICVARIABLES>
      </REQUESTDESC>
    </EXPORTDATA>
  </BODY>
</ENVELOPE>"""


def _period_to_dates(period: str) -> tuple[str, str]:
    """Convert MMYYYY period string to Tally date format (YYYYMMDD).

    Example: '032024' → ('20240301', '20240331')
    """
    if len(period) != 6 or not period.isdigit():
        raise ValueError(f'Invalid period format: {period!r}. Expected MMYYYY.')

    month = int(period[:2])
    year  = int(period[2:])
    if not (1 <= month <= 12):
        raise ValueError(f'Invalid month in period: {period!r}')

    import calendar
    _, last_day = calendar.monthrange(year, month)
    from_date = f'{year}{month:02d}01'
    to_date   = f'{year}{month:02d}{last_day:02d}'
    return from_date, to_date


def _parse_tally_response(xml_text: str) -> list[dict]:
    """Parse Tally XML response into a list of invoice dicts.

    Returns an empty list if the response is empty or unparseable.
    Each record contains: invoice_number, vendor_name, vendor_gstin,
    invoice_date, taxable_amount, igst, cgst, sgst, total_amount.
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        logger.warning('tally_mcp: XML parse error: %s', exc)
        return []

    records: list[dict] = []
    for voucher in root.iter('VOUCHER'):
        def _text(tag: str) -> str:
            el = voucher.find(tag)
            return el.text.strip() if el is not None and el.text else ''

        def _decimal(tag: str) -> Decimal:
            raw = _text(tag).replace(',', '')
            try:
                return Decimal(raw) if raw else Decimal('0')
            except Exception:
                return Decimal('0')

        record = {
            'invoice_number': _text('VOUCHERNUMBER'),
            'vendor_name':    _text('PARTYLEDGERNAME'),
            'vendor_gstin':   _text('GSTREGISTRATIONNUMBER'),
            'invoice_date':   _text('DATE'),
            'taxable_amount': str(_decimal('TAXABLEAMOUNT')),
            'igst':           str(_decimal('IGSTAMOUNT')),
            'cgst':           str(_decimal('CGSTAMOUNT')),
            'sgst':           str(_decimal('SGSTAMOUNT')),
            'total_amount':   str(_decimal('AMOUNT')),
        }
        if record['invoice_number']:  # skip empty/header rows
            records.append(record)

    return records


class TallyMCP:
    """Fetches purchase register data from Tally's local XML API.

    Args:
        host:        Tally host (default: 'localhost').
        port:        Tally XML API port (default: 9000).
        http_client: Injectable HTTP client for testing.
    """

    def __init__(
        self,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        http_client: Optional[Any] = None,
    ) -> None:
        self._host = host
        self._port = port
        self._http = http_client

    @property
    def base_url(self) -> str:
        return f'http://{self._host}:{self._port}'

    def _client(self) -> Any:
        if self._http is not None:
            return self._http
        import httpx
        return httpx

    def fetch_purchase_register(
        self,
        *,
        gstin: str,
        period: str,
        company_name: str,
    ) -> list[dict]:
        """Fetch all purchase vouchers for ``gstin`` in ``period``.

        Args:
            gstin:        Buyer GSTIN (used for validation, not sent to Tally).
            period:       MMYYYY string (e.g. '032024').
            company_name: Tally company name to query.

        Returns:
            List of invoice dicts; empty list on any error or no data.

        Raises:
            ValueError: For malformed ``period``.
        """
        from_date, to_date = _period_to_dates(period)
        xml_body = _PURCHASE_REGISTER_XML.format(
            from_date=from_date,
            to_date=to_date,
            company_name=company_name,
        )

        client = self._client()
        try:
            response = client.post(
                self.base_url,
                content=xml_body.encode('utf-8'),
                headers={'Content-Type': 'text/xml; charset=utf-8'},
                timeout=30,
            )
        except Exception as exc:
            logger.warning('tally_mcp: connection failed host=%s port=%d: %s',
                           self._host, self._port, exc)
            return []

        if response.status_code != 200:
            logger.warning('tally_mcp: non-200 response status=%s', response.status_code)
            return []

        records = _parse_tally_response(response.text)
        logger.info('tally_mcp: fetched %d records period=%s gstin=%s',
                    len(records), period, gstin)
        return records
