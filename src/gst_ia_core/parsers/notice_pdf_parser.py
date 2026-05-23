from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

import pdfplumber

from gst_ia_core.matching.normaliser import normalise_date
from gst_ia_core.models.notice import NoticeDiscrepancy, NoticeRecord, NoticeType
from gst_ia_core.models.request import ErrorCode
from gst_ia_core.parsers.base import BaseParser

# ── Constants ─────────────────────────────────────────────────────────────────

# pdfplumber text below this threshold triggers the OCR path
_OCR_THRESHOLD = 50

# ── Reference-number patterns per notice type ─────────────────────────────────
# Order matters: more-specific patterns first to avoid false matches.

_REF_PATTERNS: list[tuple[NoticeType, re.Pattern]] = [
    (NoticeType.ASMT_10, re.compile(r'ZD\d{2}\d{4}\d{6}[A-Z]')),
    (NoticeType.DRC_01,  re.compile(r'[A-Z]{2}\d{2}/DRC-01/\d+/\d{4}-\d{2}')),
    (NoticeType.DRC_03,  re.compile(r'[A-Z]{2}\d{2}/DRC-03/\d+')),
    (NoticeType.DRC_07,  re.compile(r'[A-Z]{2}\d{2}/DRC-07/\d+')),
    (NoticeType.REG_03,  re.compile(r'[A-Z]{2}\d{2}/REG-03/\d+')),
    (NoticeType.ADJ_01,  re.compile(r'[A-Z]{2}\d{2}/ADJ/\d+/\d{4}-\d{2}')),
]

# ── Field-extraction patterns ─────────────────────────────────────────────────

_GSTIN_PATTERN = re.compile(
    r'\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b'
)
_DATE_PATTERN = re.compile(
    r'(?:Notice\s+Date|Date)[:\s]+(\d{1,2}[-/]\d{1,2}[-/]\d{4}|\d{4}-\d{2}-\d{2})'
)
_DEADLINE_PATTERN = re.compile(
    r'(?:Response\s+Deadline|Deadline|reply\s+by|respond\s+by)[:\s]+'
    r'(\d{1,2}[-/]\d{1,2}[-/]\d{4}|\d{4}-\d{2}-\d{2})',
    re.IGNORECASE,
)
_DEMAND_PATTERN = re.compile(
    r'(?:Demand\s+Amount|Total\s+Demand(?:\s+Amount)?|Amount)[:\s]+'
    r'INR\s*([\d,]+(?:\.\d{1,2})?)',
    re.IGNORECASE,
)
_DISCREPANCY_PATTERN = re.compile(
    r'(?:Discrepancy\s+Amount|Discrepancies?)[:\s]+(?:INR\s*)?([\d,]+(?:\.\d{1,2})?)',
    re.IGNORECASE,
)


# ── Custom exceptions ─────────────────────────────────────────────────────────

class NoticePDFParseError(ValueError):
    def __init__(self, code: ErrorCode, detail: str) -> None:
        super().__init__(detail)
        self.code = code


# ── Text extraction ───────────────────────────────────────────────────────────

def _extract_text_pdfplumber(file_path: Path) -> str:
    try:
        with pdfplumber.open(file_path) as pdf:
            return '\n'.join(page.extract_text() or '' for page in pdf.pages)
    except Exception as exc:
        raise NoticePDFParseError(
            ErrorCode.NOTICE_PDF_UNREADABLE, f'pdfplumber failed: {exc}'
        ) from exc


def _ocr_text(file_path: Path) -> tuple[str, float]:
    """Run OCR via pytesseract. Returns (text, confidence_0_to_1).

    Raises NoticePDFParseError(NOTICE_OCR_FAILED) if tesseract is unavailable
    or produces no output.
    """
    try:
        import pytesseract  # local import so the module loads without tesseract
        from pytesseract import TesseractNotFoundError
    except ImportError as exc:
        raise NoticePDFParseError(
            ErrorCode.NOTICE_OCR_FAILED, 'pytesseract not installed'
        ) from exc

    try:
        with pdfplumber.open(file_path) as pdf:
            texts: list[str] = []
            confidences: list[float] = []
            for page in pdf.pages:
                pil_img = page.to_image(resolution=200).original
                data = pytesseract.image_to_data(
                    pil_img, output_type=pytesseract.Output.DICT, lang='eng'
                )
                words = [w for w in data['text'] if w.strip()]
                confs = [c for c, w in zip(data['conf'], data['text']) if w.strip() and c >= 0]
                texts.append(' '.join(words))
                if confs:
                    confidences.append(sum(confs) / len(confs) / 100.0)

        text = '\n'.join(texts)
        confidence = sum(confidences) / len(confidences) if confidences else 0.0
        if not text.strip():
            raise NoticePDFParseError(
                ErrorCode.NOTICE_OCR_FAILED, 'OCR produced no text'
            )
        return text, confidence

    except TesseractNotFoundError as exc:
        raise NoticePDFParseError(
            ErrorCode.NOTICE_OCR_FAILED,
            'Tesseract binary not found — install tesseract-ocr',
        ) from exc
    except NoticePDFParseError:
        raise
    except Exception as exc:
        raise NoticePDFParseError(
            ErrorCode.NOTICE_OCR_FAILED, f'OCR failed: {exc}'
        ) from exc


def extract_text_from_pdf(
    file_path: Path,
) -> tuple[str, bool, Optional[float]]:
    """Extract text from a GST notice PDF.

    Returns (text, was_ocr_processed, ocr_confidence).
    Triggers OCR if pdfplumber yields fewer than _OCR_THRESHOLD characters.
    """
    text = _extract_text_pdfplumber(file_path)
    if len(text.strip()) >= _OCR_THRESHOLD:
        return text, False, None

    # OCR path
    ocr_text, confidence = _ocr_text(file_path)
    return ocr_text, True, confidence


# ── Notice type classification ────────────────────────────────────────────────

def classify_notice_type(text: str) -> tuple[NoticeType, str]:
    """Return (notice_type, reference_number) from extracted PDF text.

    Tries each reference pattern in priority order.
    """
    for notice_type, pattern in _REF_PATTERNS:
        m = pattern.search(text)
        if m:
            return notice_type, m.group(0)

    raise NoticePDFParseError(
        ErrorCode.NOTICE_TYPE_UNRECOGNISED,
        'No known GST notice reference pattern found in text',
    )


# ── Field extraction ──────────────────────────────────────────────────────────

def _extract_gstin(text: str) -> str:
    m = _GSTIN_PATTERN.search(text)
    return m.group(1) if m else ''


def _extract_date(text: str) -> Optional[date]:
    m = _DATE_PATTERN.search(text)
    if m:
        return normalise_date(m.group(1))
    # Fallback: first DD-MM-YYYY date in text
    for token in re.findall(r'\d{1,2}[-/]\d{1,2}[-/]\d{4}', text):
        d = normalise_date(token)
        if d:
            return d
    return None


def _extract_deadline(text: str, notice_date: Optional[date]) -> date:
    m = _DEADLINE_PATTERN.search(text)
    if m:
        d = normalise_date(m.group(1))
        if d:
            return d
    # Default: 30 days from notice date
    if notice_date:
        return notice_date + timedelta(days=30)
    raise NoticePDFParseError(
        ErrorCode.NOTICE_FIELDS_INCOMPLETE,
        'Cannot determine response deadline',
    )


def _parse_inr(raw: str) -> Decimal:
    s = raw.replace(',', '').strip()
    try:
        return Decimal(s)
    except InvalidOperation:
        return Decimal('0')


def _extract_demand(text: str) -> Optional[Decimal]:
    m = _DEMAND_PATTERN.search(text)
    if m:
        val = _parse_inr(m.group(1))
        return val if val > 0 else None
    return None


def _extract_discrepancies(text: str) -> list[NoticeDiscrepancy]:
    discrepancies: list[NoticeDiscrepancy] = []
    # Look for numbered lines like "1. GSTR-1 vs GSTR-3B mismatch..."
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r'^\d+[\.\)]', stripped):
            desc = re.sub(r'^\d+[\.\)]\s*', '', stripped)
            if desc:
                # Try to extract amount and period from line
                amt_m = re.search(r'(?:INR|Rs\.?)\s*([\d,]+(?:\.\d{1,2})?)', desc, re.I)
                period_m = re.search(r'(?:Period|FY|Q[1-4])[:\s]+([^\n]+)', desc, re.I)
                discrepancies.append(NoticeDiscrepancy(
                    description=desc,
                    amount=_parse_inr(amt_m.group(1)) if amt_m else None,
                    period=period_m.group(1).strip() if period_m else None,
                ))
    return discrepancies


def _check_fields_complete(
    notice_type: NoticeType,
    reference_number: str,
    taxpayer_gstin: str,
    notice_date: Optional[date],
) -> None:
    missing: list[str] = []
    if not reference_number:
        missing.append('reference_number')
    if not taxpayer_gstin:
        missing.append('taxpayer_gstin')
    if notice_date is None:
        missing.append('notice_date')
    if missing:
        raise NoticePDFParseError(
            ErrorCode.NOTICE_FIELDS_INCOMPLETE,
            f'Missing required fields for {notice_type}: {missing}',
        )


# ── Main parser ───────────────────────────────────────────────────────────────

class NoticePDFParser(BaseParser):
    """Parse GST notice PDFs (6 types: ASMT-10, DRC-01, DRC-03, DRC-07, REG-03, ADJ-01).

    Extraction order:
    1. pdfplumber text extraction
    2. OCR fallback (pytesseract) if pdfplumber yields <50 chars
    3. Reference-number regex → notice type classification
    4. Field extraction (GSTIN, dates, demand, discrepancies)
    5. Completeness check
    """

    def parse(self, file_path: Path) -> list[NoticeRecord]:
        """Returns a single-element list containing the parsed NoticeRecord."""
        record = self.parse_notice(file_path)
        return [record]

    def parse_notice(self, file_path: Path) -> NoticeRecord:
        """Parse a GST notice PDF and return a NoticeRecord."""
        fp = Path(file_path)
        if not fp.exists():
            raise NoticePDFParseError(
                ErrorCode.NOTICE_PDF_UNREADABLE,
                f'File not found: {file_path}',
            )

        text, was_ocr, confidence = extract_text_from_pdf(fp)

        if not text.strip():
            raise NoticePDFParseError(
                ErrorCode.NOTICE_PDF_UNREADABLE,
                f'No text extracted from: {file_path}',
            )

        notice_type, reference_number = classify_notice_type(text)
        taxpayer_gstin = _extract_gstin(text)
        notice_date = _extract_date(text)
        response_deadline = _extract_deadline(text, notice_date)
        demand_amount = _extract_demand(text)
        discrepancies = _extract_discrepancies(text)

        _check_fields_complete(notice_type, reference_number, taxpayer_gstin, notice_date)

        return NoticeRecord(
            notice_type=notice_type,
            reference_number=reference_number,
            notice_date=notice_date,
            taxpayer_gstin=taxpayer_gstin,
            response_deadline=response_deadline,
            discrepancies=discrepancies,
            demand_amount_inr=demand_amount,
            was_ocr_processed=was_ocr,
            ocr_confidence=confidence,
        )
