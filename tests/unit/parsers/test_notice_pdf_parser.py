"""Notice PDF parser tests — 6 notice types, OCR fallback, field extraction."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from gst_ia_core.models.notice import NoticeType
from gst_ia_core.models.request import ErrorCode
from gst_ia_core.parsers.notice_pdf_parser import (
    NoticePDFParseError,
    NoticePDFParser,
    classify_notice_type,
    extract_text_from_pdf,
)

FIXTURES = Path(__file__).parents[2] / 'fixtures' / 'notices'


@pytest.fixture
def parser() -> NoticePDFParser:
    return NoticePDFParser()


# ─── Notice type classification ────────────────────────────────────────────────

class TestClassification:
    def test_asmt10_classified(self, parser):
        r = parser.parse_notice(FIXTURES / 'asmt10_sample.pdf')
        assert r.notice_type == NoticeType.ASMT_10

    def test_drc01_classified(self, parser):
        r = parser.parse_notice(FIXTURES / 'drc01_sample.pdf')
        assert r.notice_type == NoticeType.DRC_01

    def test_drc03_classified(self, parser):
        r = parser.parse_notice(FIXTURES / 'drc03_sample.pdf')
        assert r.notice_type == NoticeType.DRC_03

    def test_drc07_classified(self, parser):
        r = parser.parse_notice(FIXTURES / 'drc07_sample.pdf')
        assert r.notice_type == NoticeType.DRC_07

    def test_reg03_classified(self, parser):
        r = parser.parse_notice(FIXTURES / 'reg03_sample.pdf')
        assert r.notice_type == NoticeType.REG_03

    def test_adj01_classified(self, parser):
        r = parser.parse_notice(FIXTURES / 'adj01_sample.pdf')
        assert r.notice_type == NoticeType.ADJ_01


# ─── Reference number extraction ─────────────────────────────────────────────

class TestReferenceNumbers:
    def test_asmt10_reference_number(self, parser):
        r = parser.parse_notice(FIXTURES / 'asmt10_sample.pdf')
        assert r.reference_number == 'ZD292024012345A'

    def test_drc01_reference_number(self, parser):
        r = parser.parse_notice(FIXTURES / 'drc01_sample.pdf')
        assert r.reference_number == 'KA29/DRC-01/1589/2024-25'

    def test_drc03_reference_number(self, parser):
        r = parser.parse_notice(FIXTURES / 'drc03_sample.pdf')
        assert r.reference_number == 'KA29/DRC-03/0777'

    def test_drc07_reference_number(self, parser):
        r = parser.parse_notice(FIXTURES / 'drc07_sample.pdf')
        assert r.reference_number == 'KA29/DRC-07/0333'

    def test_reg03_reference_number(self, parser):
        r = parser.parse_notice(FIXTURES / 'reg03_sample.pdf')
        assert r.reference_number == 'KA29/REG-03/0099'

    def test_adj01_reference_number(self, parser):
        r = parser.parse_notice(FIXTURES / 'adj01_sample.pdf')
        assert r.reference_number == 'KA29/ADJ/0055/2024-25'


# ─── Taxpayer GSTIN extraction ────────────────────────────────────────────────

class TestGSTINExtraction:
    @pytest.mark.parametrize("fname", [
        'asmt10_sample.pdf', 'drc01_sample.pdf', 'drc03_sample.pdf',
        'drc07_sample.pdf', 'reg03_sample.pdf', 'adj01_sample.pdf',
    ])
    def test_taxpayer_gstin_extracted(self, parser, fname):
        r = parser.parse_notice(FIXTURES / fname)
        assert r.taxpayer_gstin == '29AAAAC0000A1ZW'


# ─── Date extraction ──────────────────────────────────────────────────────────

class TestDateExtraction:
    def test_asmt10_notice_date(self, parser):
        r = parser.parse_notice(FIXTURES / 'asmt10_sample.pdf')
        assert r.notice_date == date(2024, 3, 15)

    def test_asmt10_response_deadline(self, parser):
        r = parser.parse_notice(FIXTURES / 'asmt10_sample.pdf')
        assert r.response_deadline == date(2024, 4, 15)

    def test_drc01_notice_date(self, parser):
        r = parser.parse_notice(FIXTURES / 'drc01_sample.pdf')
        assert r.notice_date == date(2024, 3, 20)

    def test_drc01_response_deadline(self, parser):
        r = parser.parse_notice(FIXTURES / 'drc01_sample.pdf')
        assert r.response_deadline == date(2024, 4, 20)

    @pytest.mark.parametrize("fname", [
        'asmt10_sample.pdf', 'drc01_sample.pdf', 'drc03_sample.pdf',
        'drc07_sample.pdf', 'reg03_sample.pdf', 'adj01_sample.pdf',
    ])
    def test_all_dates_are_date_objects(self, parser, fname):
        r = parser.parse_notice(FIXTURES / fname)
        assert isinstance(r.notice_date, date)
        assert isinstance(r.response_deadline, date)


# ─── Demand amount extraction ─────────────────────────────────────────────────

class TestDemandAmount:
    def test_asmt10_demand_amount(self, parser):
        r = parser.parse_notice(FIXTURES / 'asmt10_sample.pdf')
        assert r.demand_amount_inr == Decimal('84320.00')

    def test_drc01_demand_amount(self, parser):
        r = parser.parse_notice(FIXTURES / 'drc01_sample.pdf')
        assert r.demand_amount_inr == Decimal('184320.00')

    def test_drc07_demand_amount(self, parser):
        r = parser.parse_notice(FIXTURES / 'drc07_sample.pdf')
        assert r.demand_amount_inr == Decimal('320000.00')

    def test_demand_amount_is_decimal(self, parser):
        r = parser.parse_notice(FIXTURES / 'asmt10_sample.pdf')
        assert isinstance(r.demand_amount_inr, Decimal)

    def test_reg03_no_demand_amount(self, parser):
        # REG-03 is a query notice, no demand
        r = parser.parse_notice(FIXTURES / 'reg03_sample.pdf')
        assert r.demand_amount_inr is None


# ─── was_ocr_processed flag ───────────────────────────────────────────────────

class TestOCRFlag:
    @pytest.mark.parametrize("fname", [
        'asmt10_sample.pdf', 'drc01_sample.pdf', 'drc03_sample.pdf',
        'drc07_sample.pdf', 'reg03_sample.pdf', 'adj01_sample.pdf',
    ])
    def test_normal_pdfs_not_ocr_processed(self, parser, fname):
        r = parser.parse_notice(FIXTURES / fname)
        assert r.was_ocr_processed is False
        assert r.ocr_confidence is None

    def test_scanned_pdf_triggers_ocr(self, parser):
        """Scanned PDF (<50 chars from pdfplumber) triggers OCR path.

        We mock the OCR call to return a valid ASMT-10 text since
        tesseract binary is not available in this environment.
        """
        ocr_text = (
            'GOVERNMENT OF INDIA GST DEPARTMENT\n'
            'FORM ASMT-10 SCRUTINY OF RETURNS\n'
            'Reference Number: ZD292024099999B\n'
            'Notice Date: 15-03-2024\n'
            'Taxpayer GSTIN: 29AAAAC0000A1ZW\n'
            'Response Deadline: 15-04-2024\n'
            'Demand Amount: INR 50,000.00\n'
        )
        with patch(
            'gst_ia_core.parsers.notice_pdf_parser._ocr_text',
            return_value=(ocr_text, 0.85),
        ):
            r = parser.parse_notice(FIXTURES / 'scanned_asmt10.pdf')

        assert r.was_ocr_processed is True
        assert r.ocr_confidence == pytest.approx(0.85)
        assert r.notice_type == NoticeType.ASMT_10
        assert r.reference_number == 'ZD292024099999B'

    def test_scanned_pdf_ocr_confidence_between_0_and_1(self, parser):
        ocr_text = (
            'Reference Number: ZD292024099999B\n'
            'Notice Date: 01-03-2024\n'
            'Taxpayer GSTIN: 29AAAAC0000A1ZW\n'
            'Response Deadline: 01-04-2024\n'
            'Demand Amount: INR 10,000.00\n'
        )
        with patch(
            'gst_ia_core.parsers.notice_pdf_parser._ocr_text',
            return_value=(ocr_text, 0.72),
        ):
            r = parser.parse_notice(FIXTURES / 'scanned_asmt10.pdf')

        assert 0.0 <= r.ocr_confidence <= 1.0

    def test_ocr_failure_raises_ocr_failed(self, parser):
        with patch(
            'gst_ia_core.parsers.notice_pdf_parser._ocr_text',
            side_effect=NoticePDFParseError(
                ErrorCode.NOTICE_OCR_FAILED, 'Tesseract not found'
            ),
        ):
            with pytest.raises(NoticePDFParseError) as exc_info:
                parser.parse_notice(FIXTURES / 'scanned_asmt10.pdf')
        assert exc_info.value.code == ErrorCode.NOTICE_OCR_FAILED


# ─── classify_notice_type — direct unit tests ────────────────────────────────

class TestClassifyDirectly:
    @pytest.mark.parametrize("text,expected_type,expected_ref", [
        ('Reference: ZD292024012345A text', NoticeType.ASMT_10, 'ZD292024012345A'),
        ('Ref KA29/DRC-01/1589/2024-25 notice', NoticeType.DRC_01, 'KA29/DRC-01/1589/2024-25'),
        ('Case MH27/DRC-03/0100 text', NoticeType.DRC_03, 'MH27/DRC-03/0100'),
        ('Order GJ24/DRC-07/0200', NoticeType.DRC_07, 'GJ24/DRC-07/0200'),
        ('Notice KL32/REG-03/0300', NoticeType.REG_03, 'KL32/REG-03/0300'),
        ('Order TN33/ADJ/0400/2024-25', NoticeType.ADJ_01, 'TN33/ADJ/0400/2024-25'),
    ])
    def test_classify_from_text(self, text, expected_type, expected_ref):
        notice_type, ref = classify_notice_type(text)
        assert notice_type == expected_type
        assert ref == expected_ref

    def test_unknown_reference_raises_unrecognised(self):
        with pytest.raises(NoticePDFParseError) as exc_info:
            classify_notice_type('Some random text with no notice reference')
        assert exc_info.value.code == ErrorCode.NOTICE_TYPE_UNRECOGNISED


# ─── extract_text_from_pdf unit tests ─────────────────────────────────────────

class TestExtractText:
    def test_normal_pdf_not_ocr(self):
        text, was_ocr, confidence = extract_text_from_pdf(FIXTURES / 'asmt10_sample.pdf')
        assert len(text) >= 50
        assert was_ocr is False
        assert confidence is None

    def test_scanned_pdf_triggers_ocr_path(self):
        # Verify the scanned fixture has < 50 chars from pdfplumber
        import pdfplumber
        with pdfplumber.open(FIXTURES / 'scanned_asmt10.pdf') as pdf:
            text = '\n'.join(p.extract_text() or '' for p in pdf.pages)
        assert len(text.strip()) < 50


# ─── Error handling ───────────────────────────────────────────────────────────

class TestErrorHandling:
    def test_missing_file_raises_unreadable(self, parser, tmp_path):
        with pytest.raises(NoticePDFParseError) as exc_info:
            parser.parse_notice(tmp_path / 'nonexistent.pdf')
        assert exc_info.value.code == ErrorCode.NOTICE_PDF_UNREADABLE

    def test_no_notice_ref_raises_type_unrecognised(self, parser, tmp_path):
        from reportlab.pdfgen import canvas as rlcanvas
        from reportlab.lib.pagesizes import A4
        path = tmp_path / 'no_ref.pdf'
        c = rlcanvas.Canvas(str(path), pagesize=A4)
        c.setFont('Helvetica', 10)
        _, h = A4
        c.drawString(40, h - 60, 'This PDF has lots of text but no notice reference number here.')
        c.drawString(40, h - 80, 'Taxpayer GSTIN: 29AAAAC0000A1ZW  Notice Date: 15-03-2024')
        c.drawString(40, h - 100, 'Response Deadline: 15-04-2024  Nothing else of note.')
        c.save()
        with pytest.raises(NoticePDFParseError) as exc_info:
            parser.parse_notice(path)
        assert exc_info.value.code == ErrorCode.NOTICE_TYPE_UNRECOGNISED

    def test_incomplete_fields_raises_fields_incomplete(self, parser, tmp_path):
        from reportlab.pdfgen import canvas as rlcanvas
        from reportlab.lib.pagesizes import A4
        path = tmp_path / 'incomplete.pdf'
        c = rlcanvas.Canvas(str(path), pagesize=A4)
        c.setFont('Helvetica', 10)
        _, h = A4
        # Has a valid ASMT-10 reference (type identified) but no date or GSTIN
        c.drawString(40, h - 60, 'ASMT-10 Notice')
        c.drawString(40, h - 80, 'Reference Number: ZD292024099999Z')
        c.drawString(40, h - 100, 'No date or GSTIN provided in this notice.')
        c.drawString(40, h - 120, 'Some more text to exceed the 50 char threshold for OCR.')
        c.save()
        with pytest.raises(NoticePDFParseError) as exc_info:
            parser.parse_notice(path)
        assert exc_info.value.code == ErrorCode.NOTICE_FIELDS_INCOMPLETE


# ─── parse() list wrapper ─────────────────────────────────────────────────────

class TestParseListWrapper:
    def test_parse_returns_single_element_list(self, parser):
        result = parser.parse(FIXTURES / 'asmt10_sample.pdf')
        assert isinstance(result, list)
        assert len(result) == 1

    def test_parse_element_is_notice_record(self, parser):
        from gst_ia_core.models.notice import NoticeRecord
        result = parser.parse(FIXTURES / 'asmt10_sample.pdf')
        assert isinstance(result[0], NoticeRecord)


# ─── discrepancies extraction ─────────────────────────────────────────────────

class TestDiscrepancies:
    def test_asmt10_has_discrepancy(self, parser):
        r = parser.parse_notice(FIXTURES / 'asmt10_sample.pdf')
        assert len(r.discrepancies) >= 1

    def test_discrepancy_has_description(self, parser):
        r = parser.parse_notice(FIXTURES / 'asmt10_sample.pdf')
        assert all(d.description for d in r.discrepancies)
