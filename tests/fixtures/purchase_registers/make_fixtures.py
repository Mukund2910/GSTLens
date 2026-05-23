"""Generate synthetic purchase register fixtures for all 8 source systems.

Run once:  python tests/fixtures/purchase_registers/make_fixtures.py
"""
from __future__ import annotations

from pathlib import Path

import openpyxl
from openpyxl.styles import Font

DIR = Path(__file__).parent

# Valid GSTINs (Mod-36 checksums verified in GSTIN validator tests)
_VENDORS = [
    ('27AAAAC0000A1Z0', 'Alpha Supplies Maharashtra'),   # inter-state → IGST
    ('29AAAAC0000A1ZW', 'Beta Traders Karnataka'),        # intra-state  → CGST+SGST
    ('33AAAAC0000A1Z7', 'Gamma Exports Tamil Nadu'),      # inter-state  → IGST
    ('07AAAAC0000A1Z2', 'Delta Services Delhi'),          # inter-state  → IGST
    ('24AAAAC0000A1Z6', 'Epsilon Goods Gujarat'),         # inter-state  → IGST
]

_INVOICES = [
    # gstin_idx, inv_num, date_str, taxable, igst, cgst, sgst, cess, total
    (0, 'INV/2024/001', '15-03-2024', 100000, 18000, 0, 0, 0, 118000),
    (1, 'INV-2024-002', '10-03-2024', 50000, 0, 4500, 4500, 0, 59000),
    (2, 'GE-MAR-55', '20-03-2024', 200000, 24000, 0, 0, 0, 224000),
    (3, 'DS/24/088', '05-03-2024', 80000, 14400, 0, 0, 0, 94400),
    (4, 'EG-0112', '25-03-2024', 30000, 0, 2700, 2700, 0, 35400),
]


def _data_rows() -> list[tuple]:
    rows = []
    for idx, inv_num, date_str, tx, ig, cg, sg, cs, tot in _INVOICES:
        gstin, name = _VENDORS[idx]
        rows.append((gstin, name, inv_num, date_str, tx, ig, cg, sg, cs, tot))
    return rows


# ── Tally ERP 9 ──────────────────────────────────────────────────────────────

def make_tally_erp9():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Purchase Register'

    # Row 1: merged title
    ws.append(['ABC Pvt Ltd — Purchase Register', None, None, None, None, None, None, None, None, None])
    ws.merge_cells('A1:J1')
    ws['A1'].font = Font(bold=True)

    # Row 2: period info (merged)
    ws.append(['Period: 01-Mar-2024 to 31-Mar-2024', None, None, None, None, None, None, None, None, None])
    ws.merge_cells('A2:J2')

    # Row 3: actual column headers
    ws.append(['Particulars', 'Voucher No', 'Date', 'GSTIN of Party',
               'Taxable Amt', 'IGST', 'CGST', 'SGST', 'Cess', 'Total'])

    total_row = [0] * 6  # taxable, igst, cgst, sgst, cess, total
    for gstin, name, inv_num, date_str, tx, ig, cg, sg, cs, tot in _data_rows():
        ws.append([name, inv_num, date_str, gstin, tx, ig, cg, sg, cs, tot])
        for i, v in enumerate([tx, ig, cg, sg, cs, tot]):
            total_row[i] += v

    # Running total row
    ws.append(['Total', '', '', '', total_row[0], total_row[1],
               total_row[2], total_row[3], total_row[4], total_row[5]])

    wb.save(DIR / 'tally_erp9.xlsx')
    print('Created tally_erp9.xlsx')


# ── Tally Prime ───────────────────────────────────────────────────────────────

def make_tally_prime():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Purchase'

    ws.append(['Party', 'Vch No', 'Date', 'GST No',
               'Taxable Amount', 'IGST Amount', 'CGST Amount', 'SGST Amount',
               'Cess Amount', 'Invoice Amount'])

    for gstin, name, inv_num, date_str, tx, ig, cg, sg, cs, tot in _data_rows():
        ws.append([name, inv_num, date_str, gstin, tx, ig, cg, sg, cs, tot])

    wb.save(DIR / 'tally_prime.xlsx')
    print('Created tally_prime.xlsx')


# ── Busy Accounting ───────────────────────────────────────────────────────────

def make_busy():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Purchase'

    ws.append(['Party GSTIN', 'Party Name', 'Bill No', 'Bill Date',
               'Taxable Amount', 'IGST', 'CGST', 'SGST', 'Cess', 'Total'])

    # Two vendor groups each with a summary row
    rows = _data_rows()
    # Group 1: first 3 invoices
    group1 = rows[:3]
    for gstin, name, inv_num, date_str, tx, ig, cg, sg, cs, tot in group1:
        ws.append([gstin, name, inv_num, date_str, tx, ig, cg, sg, cs, tot])
    # Summary row for group 1 (Party GSTIN blank)
    ws.append([None, 'Total', '', '',
               sum(r[4] for r in group1), sum(r[5] for r in group1),
               sum(r[6] for r in group1), sum(r[7] for r in group1),
               sum(r[8] for r in group1), sum(r[9] for r in group1)])

    # Group 2: last 2 invoices
    group2 = rows[3:]
    for gstin, name, inv_num, date_str, tx, ig, cg, sg, cs, tot in group2:
        ws.append([gstin, name, inv_num, date_str, tx, ig, cg, sg, cs, tot])
    # Summary row for group 2
    ws.append([None, 'Total', '', '',
               sum(r[4] for r in group2), sum(r[5] for r in group2),
               sum(r[6] for r in group2), sum(r[7] for r in group2),
               sum(r[8] for r in group2), sum(r[9] for r in group2)])

    wb.save(DIR / 'busy_accounting.xlsx')
    print('Created busy_accounting.xlsx')


# ── Zoho Books ────────────────────────────────────────────────────────────────

def make_zoho():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Sheet1'

    ws.append(['Vendor GSTIN', 'Vendor Name', 'Invoice#', 'Invoice Date',
               'Taxable Amount', 'IGST', 'CGST', 'SGST', 'Cess', 'Total'])

    # Zoho uses ISO dates and amounts with currency symbol
    zoho_dates = ['2024-03-15', '2024-03-10', '2024-03-20', '2024-03-05', '2024-03-25']
    for i, (gstin, name, inv_num, _date, tx, ig, cg, sg, cs, tot) in enumerate(_data_rows()):
        # Currency symbol in amounts
        def fmt(v):
            return f'₹{v:,.2f}' if v else '₹0.00'
        ws.append([gstin, name, inv_num, zoho_dates[i],
                   fmt(tx), fmt(ig), fmt(cg), fmt(sg), fmt(cs), fmt(tot)])

    wb.save(DIR / 'zoho_books.xlsx')
    print('Created zoho_books.xlsx')


# ── QuickBooks India ──────────────────────────────────────────────────────────

def make_quickbooks():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Sheet1'

    ws.append(['Vendor Tax ID', 'Vendor', 'Ref No', 'Date',
               'Taxable Amount', 'IGST', 'CGST', 'SGST', 'Cess', 'Total'])

    for gstin, name, inv_num, date_str, tx, ig, cg, sg, cs, tot in _data_rows():
        ws.append([gstin, name, inv_num, date_str, tx, ig, cg, sg, cs, tot])

    wb.save(DIR / 'quickbooks_india.xlsx')
    print('Created quickbooks_india.xlsx')


# ── Marg ERP ──────────────────────────────────────────────────────────────────

def make_marg():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Sheet1'

    ws.append(['GSTN No', 'Party', 'Bill No', 'Bill Date',
               'Taxable Amt', 'IGST', 'CGST', 'SGST', 'Cess', 'Total'])

    for gstin, name, inv_num, date_str, tx, ig, cg, sg, cs, tot in _data_rows():
        ws.append([gstin, name, inv_num, date_str, tx, ig, cg, sg, cs, tot])

    wb.save(DIR / 'marg_erp.xlsx')
    print('Created marg_erp.xlsx')


# ── Manual Excel (fuzzy column names) ────────────────────────────────────────

def make_manual_excel():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Sheet1'

    # Non-standard column names — fuzzy matching required
    ws.append(['Supplier GST', 'Supplier Name', 'Tax Invoice No', 'Invoice Date',
               'Taxable Value', 'IGST Amount', 'CGST Amount', 'SGST Amount',
               'Cess Amount', 'Grand Total'])

    for gstin, name, inv_num, date_str, tx, ig, cg, sg, cs, tot in _data_rows():
        ws.append([gstin, name, inv_num, date_str, tx, ig, cg, sg, cs, tot])

    wb.save(DIR / 'manual_excel.xlsx')
    print('Created manual_excel.xlsx')


# ── CSV Generic (with UTF-8 BOM) ─────────────────────────────────────────────

def make_csv_generic():
    lines = ['vendor_gstin,vendor_name,invoice_number,invoice_date,'
             'taxable_value,igst,cgst,sgst,cess,total']
    for gstin, name, inv_num, date_str, tx, ig, cg, sg, cs, tot in _data_rows():
        lines.append(f'{gstin},{name},{inv_num},{date_str},{tx},{ig},{cg},{sg},{cs},{tot}')

    content = '\n'.join(lines) + '\n'
    # Write with UTF-8 BOM (EF BB BF) as Tally sometimes does
    path = DIR / 'csv_generic.csv'
    path.write_bytes(b'\xef\xbb\xbf' + content.encode('utf-8'))
    print('Created csv_generic.csv (with UTF-8 BOM)')


if __name__ == '__main__':
    make_tally_erp9()
    make_tally_prime()
    make_busy()
    make_zoho()
    make_quickbooks()
    make_marg()
    make_manual_excel()
    make_csv_generic()
    print('All fixtures created.')
