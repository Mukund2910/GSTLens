"""Unit tests for Phase 16 — 5 MCP integrations.

Each MCP is tested with a mocked HTTP client / external service.
No real network calls are made.

Covers:
  ExcelMCP:     4 sheets created, correct names, returns bytes,
                Match Results sheet has conditional formatting rules
  GmailMCP:     draft_email calls correct URL, sends MIME body,
                returns draft_id; vendor_chase returns None on failure
  WhatsAppMCP:  send_message calls correct URL, validates body length,
                returns True/False; send_vendor_chase returns False on error
  SlackMCP:     post_message calls Slack API, returns True on ok:true,
                False on ok:false; post_reconciliation_alert formats message
  TallyMCP:     fetch_purchase_register POSTs XML, parses response,
                defaults to port 9000; returns [] on connection error
"""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

# ── ExcelMCP ──────────────────────────────────────────────────────────────────

from gst_ia_api.mcp.excel_mcp import SHEET_NAMES, ExcelMCP, Sheet


def _make_sheets() -> list[Sheet]:
    return [
        Sheet('Summary',      [{'itc_safe': '100000', 'itc_at_risk': '18000'}]),
        Sheet('Match Results', [{'invoice_no': 'INV-1', 'match_status': 'MATCHED'},
                                 {'invoice_no': 'INV-2', 'match_status': 'IN_PR_NOT_2B'}],
              conditional_formatting=True),
        Sheet('Vendor Risk',  [{'vendor': 'ACME', 'risk_tier': 'HIGH'}]),
        Sheet('Action Items', [{'action': 'Chase ACME', 'deadline': '2024-04-15'}]),
    ]


class TestExcelMCP:
    def test_create_workbook_returns_bytes(self):
        mcp = ExcelMCP()
        result = mcp.create_workbook(_make_sheets())
        assert isinstance(result, bytes)
        assert len(result) > 0

    def test_workbook_has_4_sheets(self):
        import openpyxl, io
        mcp = ExcelMCP()
        raw = mcp.create_workbook(_make_sheets())
        wb = openpyxl.load_workbook(io.BytesIO(raw))
        assert len(wb.sheetnames) == 4

    def test_sheet_names_correct(self):
        import openpyxl, io
        mcp = ExcelMCP()
        raw = mcp.create_workbook(_make_sheets())
        wb = openpyxl.load_workbook(io.BytesIO(raw))
        assert wb.sheetnames == list(SHEET_NAMES)

    def test_match_results_has_conditional_formatting(self):
        import openpyxl, io
        mcp = ExcelMCP()
        raw = mcp.create_workbook(_make_sheets())
        wb = openpyxl.load_workbook(io.BytesIO(raw))
        ws = wb['Match Results']
        assert len(ws.conditional_formatting) > 0

    def test_summary_sheet_has_data(self):
        import openpyxl, io
        mcp = ExcelMCP()
        raw = mcp.create_workbook(_make_sheets())
        wb = openpyxl.load_workbook(io.BytesIO(raw))
        ws = wb['Summary']
        assert ws.max_row >= 2  # header + data

    def test_empty_sheet_data_handled(self):
        mcp = ExcelMCP()
        sheets = [Sheet(name, []) for name in SHEET_NAMES]
        result = mcp.create_workbook(sheets)
        assert isinstance(result, bytes)

    def test_sheet_names_constant_matches_4_sheets(self):
        assert len(SHEET_NAMES) == 4
        assert 'Summary' in SHEET_NAMES
        assert 'Match Results' in SHEET_NAMES
        assert 'Vendor Risk' in SHEET_NAMES
        assert 'Action Items' in SHEET_NAMES


# ── GmailMCP ──────────────────────────────────────────────────────────────────

from gst_ia_api.mcp.gmail_mcp import GMAIL_API_BASE, GmailMCP


def _make_gmail_response(draft_id: str = 'draft-abc-123', status: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = {'id': draft_id}
    return resp


class TestGmailMCP:
    def test_draft_email_calls_correct_url(self):
        http = MagicMock()
        http.post.return_value = _make_gmail_response()
        mcp = GmailMCP('token-xyz', http_client=http)
        mcp.draft_email(to='vendor@example.com', subject='Chase', body='File now.')
        url = http.post.call_args[0][0]
        assert url == f'{GMAIL_API_BASE}/drafts'

    def test_draft_email_returns_draft_id(self):
        http = MagicMock()
        http.post.return_value = _make_gmail_response('draft-999')
        mcp = GmailMCP('token', http_client=http)
        result = mcp.draft_email(to='a@b.com', subject='S', body='B')
        assert result == 'draft-999'

    def test_draft_email_sends_authorization_header(self):
        http = MagicMock()
        http.post.return_value = _make_gmail_response()
        mcp = GmailMCP('my-token', http_client=http)
        mcp.draft_email(to='a@b.com', subject='S', body='B')
        headers = http.post.call_args[1]['headers']
        assert headers['Authorization'] == 'Bearer my-token'

    def test_draft_email_raises_on_non_200(self):
        http = MagicMock()
        http.post.return_value = _make_gmail_response(status=401)
        mcp = GmailMCP('bad-token', http_client=http)
        with pytest.raises(RuntimeError, match='Gmail draft creation failed'):
            mcp.draft_email(to='a@b.com', subject='S', body='B')

    def test_draft_vendor_chase_returns_none_on_failure(self):
        http = MagicMock()
        http.post.side_effect = RuntimeError('network error')
        mcp = GmailMCP('token', http_client=http)
        result = mcp.draft_vendor_chase(to='a@b.com', subject='S', email_body='B')
        assert result is None

    def test_draft_vendor_chase_returns_draft_id_on_success(self):
        http = MagicMock()
        http.post.return_value = _make_gmail_response('draft-ok')
        mcp = GmailMCP('token', http_client=http)
        result = mcp.draft_vendor_chase(to='a@b.com', subject='S', email_body='B')
        assert result == 'draft-ok'


# ── WhatsAppMCP ───────────────────────────────────────────────────────────────

from gst_ia_api.mcp.whatsapp_mcp import MAX_BODY_CHARS, WhatsAppMCP


def _make_wa_response(status: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status
    return resp


class TestWhatsAppMCP:
    def test_send_message_returns_true_on_200(self):
        http = MagicMock()
        http.post.return_value = _make_wa_response(200)
        mcp = WhatsAppMCP('phone-id', 'token', http_client=http)
        assert mcp.send_message(to='+919876543210', body='File invoice.') is True

    def test_send_message_returns_false_on_4xx(self):
        http = MagicMock()
        http.post.return_value = _make_wa_response(400)
        mcp = WhatsAppMCP('phone-id', 'token', http_client=http)
        assert mcp.send_message(to='+91987', body='Body') is False

    def test_send_message_includes_to_in_payload(self):
        http = MagicMock()
        http.post.return_value = _make_wa_response()
        mcp = WhatsAppMCP('phone-id', 'tok', http_client=http)
        mcp.send_message(to='+919876543210', body='Hi')
        raw_body = http.post.call_args[1]['content']
        payload = json.loads(raw_body)
        assert payload['to'] == '+919876543210'

    def test_send_message_raises_on_body_too_long(self):
        mcp = WhatsAppMCP('pid', 'tok')
        with pytest.raises(ValueError, match='too long'):
            mcp.send_message(to='+91987', body='X' * (MAX_BODY_CHARS + 1))

    def test_max_body_chars_is_300(self):
        assert MAX_BODY_CHARS == 300

    def test_send_vendor_chase_returns_false_on_exception(self):
        http = MagicMock()
        http.post.side_effect = RuntimeError('network error')
        mcp = WhatsAppMCP('pid', 'tok', http_client=http)
        assert mcp.send_vendor_chase(to='+91987', body='Msg') is False

    def test_send_message_posts_to_correct_url(self):
        http = MagicMock()
        http.post.return_value = _make_wa_response()
        mcp = WhatsAppMCP('my-phone-id', 'tok', http_client=http)
        mcp.send_message(to='+91987', body='Hi')
        url = http.post.call_args[0][0]
        assert 'my-phone-id' in url
        assert 'messages' in url


# ── SlackMCP ──────────────────────────────────────────────────────────────────

from gst_ia_api.mcp.slack_mcp import DEFAULT_CHANNEL, SLACK_API_POST, SlackMCP


def _make_slack_response(ok: bool = True, status: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = {'ok': ok}
    return resp


class TestSlackMCP:
    def test_post_message_returns_true_when_ok(self):
        http = MagicMock()
        http.post.return_value = _make_slack_response(ok=True)
        mcp = SlackMCP('xoxb-token', http_client=http)
        assert mcp.post_message(text='Alert!') is True

    def test_post_message_returns_false_when_not_ok(self):
        http = MagicMock()
        http.post.return_value = _make_slack_response(ok=False)
        mcp = SlackMCP('xoxb-token', http_client=http)
        assert mcp.post_message(text='Alert!') is False

    def test_post_message_sends_to_default_channel(self):
        http = MagicMock()
        http.post.return_value = _make_slack_response()
        mcp = SlackMCP('tok', http_client=http)
        mcp.post_message(text='Hi')
        payload = json.loads(http.post.call_args[1]['content'])
        assert payload['channel'] == DEFAULT_CHANNEL

    def test_post_message_custom_channel(self):
        http = MagicMock()
        http.post.return_value = _make_slack_response()
        mcp = SlackMCP('tok', http_client=http)
        mcp.post_message(channel='#custom', text='Hi')
        payload = json.loads(http.post.call_args[1]['content'])
        assert payload['channel'] == '#custom'

    def test_post_message_posts_to_slack_api(self):
        http = MagicMock()
        http.post.return_value = _make_slack_response()
        mcp = SlackMCP('tok', http_client=http)
        mcp.post_message(text='Hi')
        assert http.post.call_args[0][0] == SLACK_API_POST

    def test_post_message_returns_false_on_http_error(self):
        http = MagicMock()
        http.post.return_value = _make_slack_response(status=500)
        mcp = SlackMCP('tok', http_client=http)
        assert mcp.post_message(text='Hi') is False

    def test_reconciliation_alert_contains_itc_amount(self):
        http = MagicMock()
        http.post.return_value = _make_slack_response()
        mcp = SlackMCP('tok', http_client=http)
        mcp.post_reconciliation_alert(
            client_name='Sharma Pvt Ltd',
            period='032024',
            itc_at_risk_inr=Decimal('125000'),
            high_risk_vendors=['VENDOR_A', 'VENDOR_B'],
            filing_deadline='2024-04-15',
        )
        text = json.loads(http.post.call_args[1]['content'])['text']
        assert '125' in text
        assert 'Sharma Pvt Ltd' in text

    def test_reconciliation_alert_returns_false_on_exception(self):
        http = MagicMock()
        http.post.side_effect = RuntimeError('Slack down')
        mcp = SlackMCP('tok', http_client=http)
        result = mcp.post_reconciliation_alert(
            client_name='X', period='032024',
            itc_at_risk_inr=Decimal('0'),
            high_risk_vendors=[], filing_deadline='2024-04-15',
        )
        assert result is False

    def test_default_channel_is_gst_alerts(self):
        assert DEFAULT_CHANNEL == '#gst-alerts'


# ── TallyMCP ──────────────────────────────────────────────────────────────────

from gst_ia_api.mcp.tally_mcp import DEFAULT_PORT, TallyMCP, _parse_tally_response, _period_to_dates

_TALLY_XML_RESPONSE = """\
<ENVELOPE>
  <BODY>
    <DATA>
      <COLLECTION>
        <VOUCHER>
          <VOUCHERNUMBER>PUR/001</VOUCHERNUMBER>
          <PARTYLEDGERNAME>ACME Suppliers</PARTYLEDGERNAME>
          <GSTREGISTRATIONNUMBER>27AAPFU0939F1ZV</GSTREGISTRATIONNUMBER>
          <DATE>20240315</DATE>
          <TAXABLEAMOUNT>100000.00</TAXABLEAMOUNT>
          <IGSTAMOUNT>18000.00</IGSTAMOUNT>
          <CGSTAMOUNT>0.00</CGSTAMOUNT>
          <SGSTAMOUNT>0.00</SGSTAMOUNT>
          <AMOUNT>118000.00</AMOUNT>
        </VOUCHER>
        <VOUCHER>
          <VOUCHERNUMBER>PUR/002</VOUCHERNUMBER>
          <PARTYLEDGERNAME>Beta Traders</PARTYLEDGERNAME>
          <GSTREGISTRATIONNUMBER>07AABCT1332L1ZT</GSTREGISTRATIONNUMBER>
          <DATE>20240320</DATE>
          <TAXABLEAMOUNT>50000.00</TAXABLEAMOUNT>
          <IGSTAMOUNT>0.00</IGSTAMOUNT>
          <CGSTAMOUNT>4500.00</CGSTAMOUNT>
          <SGSTAMOUNT>4500.00</SGSTAMOUNT>
          <AMOUNT>59000.00</AMOUNT>
        </VOUCHER>
      </COLLECTION>
    </DATA>
  </BODY>
</ENVELOPE>"""


def _make_tally_response(xml: str = _TALLY_XML_RESPONSE, status: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status
    resp.text = xml
    return resp


class TestTallyMCP:
    def test_default_port_is_9000(self):
        assert DEFAULT_PORT == 9000

    def test_base_url_uses_default_port(self):
        mcp = TallyMCP()
        assert ':9000' in mcp.base_url

    def test_fetch_posts_to_localhost(self):
        http = MagicMock()
        http.post.return_value = _make_tally_response()
        mcp = TallyMCP(http_client=http)
        mcp.fetch_purchase_register(
            gstin='27AAPFU0939F1ZV', period='032024', company_name='Test Co'
        )
        url = http.post.call_args[0][0]
        assert 'localhost' in url
        assert '9000' in url

    def test_fetch_sends_xml_content_type(self):
        http = MagicMock()
        http.post.return_value = _make_tally_response()
        mcp = TallyMCP(http_client=http)
        mcp.fetch_purchase_register(
            gstin='27AAPFU0939F1ZV', period='032024', company_name='Test Co'
        )
        headers = http.post.call_args[1]['headers']
        assert 'xml' in headers['Content-Type'].lower()

    def test_fetch_parses_two_vouchers(self):
        http = MagicMock()
        http.post.return_value = _make_tally_response()
        mcp = TallyMCP(http_client=http)
        result = mcp.fetch_purchase_register(
            gstin='27AAPFU0939F1ZV', period='032024', company_name='Test Co'
        )
        assert len(result) == 2

    def test_fetch_returns_correct_fields(self):
        http = MagicMock()
        http.post.return_value = _make_tally_response()
        mcp = TallyMCP(http_client=http)
        result = mcp.fetch_purchase_register(
            gstin='27AAPFU0939F1ZV', period='032024', company_name='Test Co'
        )
        rec = result[0]
        assert rec['invoice_number'] == 'PUR/001'
        assert rec['vendor_name'] == 'ACME Suppliers'
        assert rec['vendor_gstin'] == '27AAPFU0939F1ZV'

    def test_fetch_returns_empty_on_connection_error(self):
        http = MagicMock()
        http.post.side_effect = RuntimeError('Connection refused')
        mcp = TallyMCP(http_client=http)
        result = mcp.fetch_purchase_register(
            gstin='27AAPFU0939F1ZV', period='032024', company_name='Co'
        )
        assert result == []

    def test_fetch_returns_empty_on_non_200(self):
        http = MagicMock()
        http.post.return_value = _make_tally_response(status=503)
        mcp = TallyMCP(http_client=http)
        result = mcp.fetch_purchase_register(
            gstin='27AAPFU0939F1ZV', period='032024', company_name='Co'
        )
        assert result == []

    def test_parse_tally_response_valid_xml(self):
        records = _parse_tally_response(_TALLY_XML_RESPONSE)
        assert len(records) == 2
        assert records[0]['invoice_number'] == 'PUR/001'

    def test_parse_tally_response_bad_xml_returns_empty(self):
        records = _parse_tally_response('<not valid xml >>>')
        assert records == []

    def test_period_to_dates_march_2024(self):
        from_d, to_d = _period_to_dates('032024')
        assert from_d == '20240301'
        assert to_d == '20240331'

    def test_period_to_dates_february_2024_leap_year(self):
        from_d, to_d = _period_to_dates('022024')
        assert to_d == '20240229'  # 2024 is a leap year

    def test_period_to_dates_invalid_raises(self):
        with pytest.raises(ValueError):
            _period_to_dates('13_2024')  # wrong format
        with pytest.raises(ValueError):
            _period_to_dates('132024')   # invalid month 13
