"""Generate synthetic GST notice PDF fixtures for all 6 notice types + 1 scanned.

Run once:  python tests/fixtures/notices/make_fixtures.py
"""
from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

DIR = Path(__file__).parent

# ── Generic helper ────────────────────────────────────────────────────────────

def _make_pdf(filename: str, lines: list[str]) -> None:
    path = DIR / filename
    c = canvas.Canvas(str(path), pagesize=A4)
    width, height = A4
    y = height - 60
    for line in lines:
        if y < 60:
            c.showPage()
            y = height - 60
        c.setFont('Helvetica', 10)
        c.drawString(40, y, line)
        y -= 16
    c.save()
    print(f'Created {filename}')


# ── ASMT-10 ───────────────────────────────────────────────────────────────────

def make_asmt10():
    _make_pdf('asmt10_sample.pdf', [
        'GOVERNMENT OF INDIA — GST DEPARTMENT',
        'FORM ASMT-10 — SCRUTINY OF RETURNS',
        '',
        'Reference Number: ZD292024012345A',
        'Notice Date: 15-03-2024',
        'Taxpayer GSTIN: 29AAAAC0000A1ZW',
        'Response Deadline: 15-04-2024',
        '',
        'To,',
        'M/s ABC Pvt Ltd',
        '123 MG Road, Bengaluru - 560001',
        '',
        'Subject: Scrutiny of returns for FY 2023-24 Q3',
        '',
        'Discrepancies observed:',
        '1. GSTR-1 vs GSTR-3B mismatch in ITC claimed',
        '   Period: Q3 FY 2023-24',
        '   Discrepancy Amount: INR 84,320',
        '',
        'You are directed to furnish explanation within 30 days.',
        '',
        'Demand Amount: INR 84,320.00',
        '',
        'Issued by: GSTIN Authority, Bengaluru',
    ])


# ── DRC-01 ────────────────────────────────────────────────────────────────────

def make_drc01():
    _make_pdf('drc01_sample.pdf', [
        'GOVERNMENT OF INDIA — GST DEPARTMENT',
        'FORM DRC-01 — SHOW CAUSE NOTICE',
        '',
        'Reference Number: KA29/DRC-01/1589/2024-25',
        'Notice Date: 20-03-2024',
        'Taxpayer GSTIN: 29AAAAC0000A1ZW',
        'Response Deadline: 20-04-2024',
        '',
        'Show Cause Notice under Section 73 of CGST Act 2017',
        '',
        'Grounds:',
        '1. Excess ITC claimed in GSTR-3B vs GSTR-2B',
        '   Period: April 2023 to September 2023',
        '   Amount: INR 1,84,320.00',
        '',
        'You are required to show cause why the said amount should not',
        'be recovered along with interest and penalty.',
        '',
        'Demand Amount: INR 1,84,320.00',
    ])


# ── DRC-03 ────────────────────────────────────────────────────────────────────

def make_drc03():
    _make_pdf('drc03_sample.pdf', [
        'GOVERNMENT OF INDIA — GST DEPARTMENT',
        'FORM DRC-03 — VOLUNTARY TAX PAYMENT',
        '',
        'Reference Number: KA29/DRC-03/0777',
        'Notice Date: 10-03-2024',
        'Taxpayer GSTIN: 29AAAAC0000A1ZW',
        'Response Deadline: 10-04-2024',
        '',
        'Voluntary payment of tax under Section 74 of CGST Act 2017',
        '',
        'Period Covered: October 2023 to December 2023',
        'Amount Paid: INR 45,000.00',
        'Reference: UTR/20240310/001234',
        '',
        'This is an acknowledgement of voluntary payment.',
    ])


# ── DRC-07 ────────────────────────────────────────────────────────────────────

def make_drc07():
    _make_pdf('drc07_sample.pdf', [
        'GOVERNMENT OF INDIA — GST DEPARTMENT',
        'FORM DRC-07 — ORDER OF DEMAND',
        '',
        'Reference Number: KA29/DRC-07/0333',
        'Notice Date: 25-03-2024',
        'Taxpayer GSTIN: 29AAAAC0000A1ZW',
        'Response Deadline: 25-05-2024',
        '',
        'Order of demand under Section 73(9) of CGST Act 2017',
        '',
        'Demand raised for the period: FY 2022-23',
        'Tax demand: INR 2,50,000.00',
        'Interest: INR 45,000.00',
        'Penalty: INR 25,000.00',
        'Total Demand Amount: INR 3,20,000.00',
        '',
        'Payment to be made within 3 months of this order.',
    ])


# ── REG-03 ────────────────────────────────────────────────────────────────────

def make_reg03():
    _make_pdf('reg03_sample.pdf', [
        'GOVERNMENT OF INDIA — GST DEPARTMENT',
        'FORM REG-03 — NOTICE FOR REGISTRATION',
        '',
        'Reference Number: KA29/REG-03/0099',
        'Notice Date: 05-03-2024',
        'Taxpayer GSTIN: 29AAAAC0000A1ZW',
        'Response Deadline: 05-04-2024',
        '',
        'Notice seeking clarification on registration application',
        '',
        'Queries:',
        '1. Please provide proof of principal place of business.',
        '2. Please clarify nature of taxable supply.',
        '3. Please provide latest bank statement.',
        '',
        'Please respond to each query with supporting documents.',
    ])


# ── ADJ-01 ────────────────────────────────────────────────────────────────────

def make_adj01():
    _make_pdf('adj01_sample.pdf', [
        'GOVERNMENT OF INDIA — GST DEPARTMENT',
        'FORM ADJ-01 — ADJUDICATION ORDER',
        '',
        'Reference Number: KA29/ADJ/0055/2024-25',
        'Notice Date: 18-03-2024',
        'Taxpayer GSTIN: 29AAAAC0000A1ZW',
        'Response Deadline: 18-06-2024',
        '',
        'Adjudication Order under Section 75 of CGST Act 2017',
        '',
        'Order confirms demand of INR 1,10,000.00',
        'Tax: INR 84,320.00',
        'Interest: INR 15,680.00',
        'Penalty: INR 10,000.00',
        '',
        'Demand Amount: INR 1,10,000.00',
        '',
        'Appeal may be filed before the Appellate Authority within 3 months.',
    ])


# ── Scanned ASMT-10 (for OCR path) ───────────────────────────────────────────

def make_scanned_asmt10():
    """Create a minimal text PDF that will trigger OCR (short text content)."""
    path = DIR / 'scanned_asmt10.pdf'
    c = canvas.Canvas(str(path), pagesize=A4)
    width, height = A4
    # Write very minimal text so pdfplumber returns < 50 chars
    # In real scanned PDFs, pdfplumber gets no text at all
    c.setFont('Helvetica', 8)
    c.drawString(40, height - 60, 'ZD2920240009999B')  # just the ref number
    c.save()
    print('Created scanned_asmt10.pdf')


if __name__ == '__main__':
    make_asmt10()
    make_drc01()
    make_drc03()
    make_drc07()
    make_reg03()
    make_adj01()
    make_scanned_asmt10()
    print('All notice fixtures created.')
