# GST ITC Reconciliation — Complete Logic Document

**Derived from:** Manual reconciliation of Sam Contech Private Limited  
**Files:** `032026_06ABOCS6661H1ZV_GSTR2B_25052026.xlsx` + `Purchase_Books_Mar-26.xlsx`  
**Validated output:** Net ITC Safe ₹15,92,812.42 | CDNR reduction −₹1,741.55  
**Dependencies:** `openpyxl`, `rapidfuzz`, `python-dateutil`, `decimal`  
**LLM role:** PR column detection only — zero financial data ever sent to LLM

---

## Chapter 1 — The Data Model

One unified record structure. Both parsers produce this shape. The engine consumes it.

```python
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional

@dataclass
class Invoice:
    source:              str            # 'gstr2b' | 'purchase_register'
    vendor_gstin:        str            # '' is valid — Tally has no GSTIN column
    vendor_name:         str            # trade name from GSTR-2B; Particulars from Tally
    invoice_number:      str            # raw string — normalisation happens inside engine
    invoice_date:        date
    supply_type:         str            # 'B2B'|'B2BA'|'CDNR'|'CDNA'|'DNR'|'ISD'|'IMPG'|'IMPGSEZ'
    taxable_value:       Decimal
    igst:                Decimal
    cgst:                Decimal
    sgst:                Decimal
    cess:                Decimal
    total_tax:           Decimal        # igst+cgst+sgst+cess — ALWAYS computed, never read from a column
    total_value:         Decimal        # taxable_value + total_tax
    itc_available:       bool           # False = ITC blocked at portal level
    itc_eligible_amount: Decimal        # what can actually be claimed (elgblitc from JSON)
    is_reverse_charge:   bool
    itc_blocked_reason:  Optional[str]  # populated when itc_available = False
    filing_date:         Optional[date] # supplier's GSTR-1 filing date — GSTR-2B only
```

**Three rules that must never be broken:**

1. `total_tax` is always `igst + cgst + sgst + cess`. Never read it from a "Tax Amount" column.
2. `itc_eligible_amount` = `total_tax` when `itc_available=True` and `elgblitc` is absent; = `Decimal('0')` when blocked.
3. Every amount field is `Decimal`. Never `float`. Never `int` for money.

---

## Chapter 2 — GSTR-2B Excel Parsing

### 2.1 File structure reality

The GSTN portal Excel is consistent across all portal downloads. Every data sheet:

```
Row 0:  "Goods and Services Tax - GSTR-2B"  ← title banner
Row 1:  blank
Row 2:  blank
Row 3:  section heading ("Taxable inward supplies from registered persons")
Row 4:  column group headers (merged cells)
Row 5:  sub-column headers (actual field names)
Row 6+: data rows — column 0 always contains a valid GSTIN
```

**Do not hardcode row 6.** Scan forward and find the first row where column 0 matches the GSTIN pattern. This handles any future portal version that adds or removes header rows.

```python
import re
GSTIN_RE = re.compile(r'^\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]$')

def find_data_start(worksheet, gstin_col=0, default=7):
    for idx, row in enumerate(
            worksheet.iter_rows(min_row=1, max_row=20, values_only=True), start=1):
        cell = str(row[gstin_col] or '').strip().upper()
        if GSTIN_RE.match(cell):
            return idx
    return default
```

### 2.2 Sheets to parse and their order

Parse in this order. Skip silently if absent or empty.

| Sheet name | Content | Notes |
|---|---|---|
| `B2B` | Regular inward supplies | Primary data — most invoices here |
| `B2BA` | Amendments to B2B | GSTIN at col 2, not col 0 |
| `B2B-CDNR` | Credit and debit notes | Use `note_type` not `itc_available` for ITC direction |
| `B2B-CDNRA` | Amendments to CDNR | Extra original cols at start |
| `B2B-DNR` | Standalone debit notes (newer portal) | Separate from CDNR |
| `ISD` | Input Service Distributor credits | Not matched against PR |
| `IMPG` | Import via customs (no supplier GSTIN) | Not matched against PR |
| `IMPGSEZ` | Import from SEZ (has supplier GSTIN) | Not matched against PR |
| `B2B (ITC Reversal)` | Rule 37A reversals — same cols as B2B | Force `itc_available=False` |
| `B2B(Rejected)` | IMS-rejected invoices | Force `itc_available=False` |
| `B2B-CDNR(Rejected)` | IMS-rejected credit/debit notes | Force `itc_available=False` |

### 2.3 B2B column mapping (0-indexed, confirmed from actual portal download)

```
Col  0  → vendor GSTIN
Col  1  → vendor trade/legal name
Col  2  → invoice number
Col  3  → invoice type (Regular / Debit Note / Bill of Supply)
Col  4  → invoice date         — DD/MM/YYYY string or Excel serial integer
Col  5  → invoice value (total including GST)
Col  6  → place of supply (state name or code)
Col  7  → reverse charge       — "Yes" / "No"
Col  8  → taxable value
Col  9  → IGST
Col 10  → CGST
Col 11  → SGST / State UT Tax
Col 12  → Cess
Col 13  → GSTR-1 filing period (e.g. "Mar'26")
Col 14  → GSTR-1 filing date
Col 15  → ITC Availability     — "Yes" / "No"
Col 16  → Reason (if ITC blocked)
Col 17  → Applicable % of tax rate
Col 18  → Source (E-Invoice / blank)
Col 19  → IRN hash
Col 20  → IRN date
```

### 2.4 B2BA column mapping (data starts row 8 — 3-row merged header)

B2BA has two extra columns at the start for the original invoice being amended:

```
Col  0  → original invoice number   ← store this for cross-referencing
Col  1  → original invoice date
Col  2  → vendor GSTIN              ← GSTIN is at col 2, NOT col 0
Col  3  → vendor name
Col  4  → revised invoice number    ← becomes invoice_number
Col  5  → invoice type
Col  6  → revised invoice date      ← becomes invoice_date
Col  7  → invoice value
Col  8  → place of supply
Col  9  → reverse charge
Col 10  → taxable value
Col 11  → IGST
Col 12  → CGST
Col 13  → SGST
Col 14  → Cess
```

### 2.5 B2B-CDNR column mapping

```
Col  0  → vendor GSTIN
Col  1  → vendor name
Col  2  → note number
Col  3  → note type              — "Credit Note" or "Debit Note" — USE THIS for ITC direction
Col  4  → note supply type ("Regular")
Col  5  → note date
Col  6  → note value
Col  7  → place of supply
Col  8  → reverse charge
Col  9  → taxable value
Col 10  → IGST
Col 11  → CGST
Col 12  → SGST
Col 13  → Cess
Col 14  → "Whether ITC to be reduced" (Yes / No)
Col 15-18 → ITC reduction amounts per component (IGST/CGST/SGST/Cess)
Col 19  → remarks
Col 20  → GSTR-1 period
Col 21  → GSTR-1 filing date
Col 22  → ITC Availability
Col 23  → Reason
```

**Critical CDNR rule:** Do NOT use column 22 (`itc_available`) to decide ITC impact direction. The portal sets `itc_available = Yes` on valid credit notes, meaning the reduction is confirmed and should be applied. This is semantically inverted from what the field name implies. Use `note_type` exclusively:

- `"Credit Note"` → `itc_impact = -total_tax` (reduces ITC)
- `"Debit Note"` → `itc_impact = +total_tax` (increases ITC)

### 2.6 Date parsing

openpyxl returns dates in three different forms depending on cell formatting. Handle all three. Guard against `bool` which is a subclass of `int` in Python.

```python
from datetime import date, datetime, timedelta
from dateutil import parser as dateutil_parser

def parse_gstr2b_date(val):
    if val is None:
        return None
    if isinstance(val, bool):
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    # Excel serial integer — openpyxl returns these for unformatted date cells
    if isinstance(val, (int, float)):
        serial = int(val)
        if 1 <= serial <= 109574:  # range: 1900-01-01 to 2199-12-31
            return (date(1899, 12, 30) + timedelta(days=serial))
        return None
    s = str(val).strip()
    if not s:
        return None
    # Numeric string serial — Tally sometimes exports date as "45123"
    if s.isdigit() and 1 <= int(s) <= 109574:
        return (date(1899, 12, 30) + timedelta(days=int(s)))
    # Compact YYYYMMDD — no separators
    if re.match(r'^\d{8}$', s):
        try:
            return date(int(s[:4]), int(s[4:6]), int(s[6:8]))
        except ValueError:
            pass
    # All other formats — dateutil with dayfirst=True for Indian DD/MM/YYYY convention
    try:
        return dateutil_parser.parse(s, dayfirst=True).date()
    except Exception:
        return None
```

### 2.7 Amount parsing

```python
from decimal import Decimal, InvalidOperation

def parse_amount(val):
    if val is None:
        return Decimal('0')
    if isinstance(val, bool):
        return Decimal('0')
    # openpyxl returns float for numeric cells
    # Convert via string to avoid float precision issues
    if isinstance(val, (int, float)):
        return Decimal(str(val))
    s = str(val).strip()
    # Strip rupee symbol, Indian comma separators, spaces
    s = re.sub(r'[₹,\s]', '', s)
    if not s or s == '-':
        return Decimal('0')
    try:
        return Decimal(s)
    except InvalidOperation:
        return Decimal('0')
```

### 2.8 Building one Invoice record from a B2B row

```python
def build_b2b_record(row, is_rejected=False):
    igst    = parse_amount(row[9])
    cgst    = parse_amount(row[10])
    sgst    = parse_amount(row[11])
    cess    = parse_amount(row[12])
    taxable = parse_amount(row[8])
    total_tax = igst + cgst + sgst + cess   # always computed from components

    itc_avl_raw   = str(row[15] or '').strip().lower()
    itc_available = (itc_avl_raw == 'yes') and not is_rejected

    # elgblitc does not exist in Excel format
    # Fall back to total_tax when ITC is available
    eligible = total_tax if itc_available else Decimal('0')

    return Invoice(
        source='gstr2b',
        vendor_gstin=str(row[0] or '').strip().upper(),
        vendor_name=str(row[1] or '').strip(),
        invoice_number=str(row[2] or '').strip(),
        invoice_date=parse_gstr2b_date(row[4]),
        supply_type='B2B',
        taxable_value=taxable,
        igst=igst, cgst=cgst, sgst=sgst, cess=cess,
        total_tax=total_tax,
        total_value=taxable + total_tax,
        itc_available=itc_available,
        itc_eligible_amount=eligible,
        is_reverse_charge=str(row[7] or '').strip().lower() == 'yes',
        itc_blocked_reason=str(row[16] or '').strip() or None,
        filing_date=parse_gstr2b_date(row[14]),
    )
```

---

## Chapter 3 — GSTR-2B JSON Parsing

### 3.1 Schema version detection

GSTN has released three JSON schema versions. Auto-detect from top-level structure:

```python
def detect_schema_version(root):
    if 'data' in root:
        if isinstance(root['data'], dict) and 'docdata' in root['data']:
            return 'v3'   # newest  — root.data.docdata.b2b
        return 'v2'       # middle  — root.data.b2b
    if any(k in root for k in ('b2b', 'b2ba', 'cdnr', 'cdna')):
        return 'v1'       # oldest  — root.b2b directly
    raise ValueError('Unknown GSTR-2B JSON schema version')

def get_doc_section(root, version):
    if version == 'v3':
        return root['data']['docdata']
    if version == 'v2':
        return root['data']
    return root   # v1
```

### 3.2 JSON structure — B2B supplier block

All three versions share this inner structure once you reach the doc section:

```json
{
  "b2b": [
    {
      "ctin":     "27AACCN6194P1ZP",
      "trdnm":    "AIR INDIA LIMITED",
      "supfildt": "11-05-2026",
      "supprd":   "Apr'26",
      "inv": [
        {
          "inum":      "272712BP04ABX327",
          "dt":        "09/04/2026",
          "val":       7979.00,
          "pos":       "06",
          "rev":       "N",
          "rchrg":     "N",
          "itcavl":    "Y",
          "elgblitc":  318.00,
          "diffprcnt": null,
          "itms": [
            {
              "num": 1,
              "itm_det": {
                "rt":    5,
                "txval": 6359.00,
                "igst":  318.00,
                "cgst":  0,
                "sgst":  0,
                "cess":  0
              }
            }
          ]
        }
      ]
    }
  ]
}
```

### 3.3 JSON field mappings

**Supplier level:**

```
ctin      → vendor_gstin
trdnm     → vendor_name
supfildt  → filing_date
supprd    → gstr1_period (informational)
```

**Invoice level:**

```
inum      → invoice_number
dt        → invoice_date (DD/MM/YYYY or DD-MM-YYYY)
val       → invoice_value (total including GST — informational only)
pos       → place_of_supply
rev       → is_reverse_charge in some versions ('Y'/'N')
rchrg     → is_reverse_charge in other versions — check both rev and rchrg
itcavl    → itc_available ('Y' = True)
elgblitc  → itc_eligible_amount — AUTHORITATIVE, use over total_tax
diffprcnt → diff_percent (non-null = GSTN flagged a rate discrepancy)
```

**Tax at `itms[n].itm_det` level:**

```
rt    → gst_rate (percentage)
txval → taxable_value for this line item
igst  → IGST
cgst  → CGST
sgst  → SGST
cess  → Cess
```

When an invoice has multiple `itms` entries (multiple GST rates on one invoice), sum all components:

```python
def sum_itm_det(itms, field):
    total = Decimal('0')
    for item in itms:
        val = item.get('itm_det', {}).get(field)
        if val is not None:
            total += Decimal(str(val))
    return total
```

### 3.4 ITC eligible amount logic in JSON

`elgblitc` is the portal's confirmed eligible ITC. Always prefer it over `total_tax`:

```python
def get_itc_eligible(itcavl, elgblitc, total_tax):
    available = str(itcavl or '').upper() == 'Y'
    if not available:
        return Decimal('0')
    if elgblitc is not None:
        return Decimal(str(elgblitc))
    return total_tax   # fallback when elgblitc absent
```

### 3.5 CDNR in JSON

```json
{
  "cdnr": [
    {
      "ctin": "08AAACW6009L1Z4",
      "nt": [
        {
          "ntnum":     "NBH26SHC03977",
          "typ":       "C",
          "dt":        "12/03/2026",
          "val":       1862.00,
          "pos":       "08",
          "rev":       "N",
          "itcavl":    "Y",
          "elgblitc":  284.03,
          "itms":      [...]
        }
      ]
    }
  ]
}
```

**Field mapping:**

```
ntnum  → invoice_number (note number)
typ    → note direction: 'C' = Credit Note, 'D' = Debit Note
dt     → invoice_date
val    → note_value (total including GST)
```

**ITC direction rule — use `typ`, never `itcavl`:**

- `typ == 'C'` → `itc_impact = -total_tax` (reduces ITC)
- `typ == 'D'` → `itc_impact = +total_tax` (increases ITC)

---

## Chapter 4 — Purchase Register Parsing

### 4.1 The core problem

No two clients have the same PR format. Solution: two strict steps.

1. **LLM call** — detect column layout from structure only. Zero financial data is ever sent.
2. **Deterministic extraction** — use the detected column map. Pure Python from this point forward.

### 4.2 Step 1 — Build a type-hinted preview for the LLM

Read the first 20 rows of every sheet. Convert each cell to a type hint, not its value. Financial amounts appear as `<num>` — the LLM sees position and type, not rupees.

```python
import openpyxl
from datetime import date, datetime

def cell_type_hint(val):
    if val is None:
        return None
    if isinstance(val, bool):
        return f'text:{val}'
    if isinstance(val, (datetime, date)):
        return '<date>'
    if isinstance(val, (int, float)):
        return '<num>'
    s = str(val).strip()
    if not s:
        return None
    # Detect GSTIN — show prefix only, never the full value
    if re.match(r'^\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]$', s.upper()):
        return f'<gstin:{s[:6]}...>'
    # Detect amount-like string (Indian comma formatting)
    cleaned = re.sub(r'[Rs.,\s]', '', s)
    try:
        float(cleaned)
        return '<num>'
    except ValueError:
        pass
    # Everything else: literal text, truncated
    return f'text:{s[:30]}'

def build_pr_preview(file_path):
    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    sheets = {}
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = []
        for row in ws.iter_rows(min_row=1, max_row=20, values_only=True):
            hints = [cell_type_hint(c) for c in row]
            if any(h is not None for h in hints):
                rows.append(hints)
        if rows:
            sheets[sheet_name] = rows
    wb.close()
    return sheets
```

### 4.3 Step 2 — LLM prompt (structure-only, zero financial data)

Send the preview to the LLM. It reasons about column positions and header text. It never sees any rupee amounts.

```
You are mapping an Indian GST purchase register Excel file to standard fields.
No financial amounts are shown — only cell types and positions.

Cell notation:
  <date>         = a date value
  <num>          = a numeric value (could be amount, quantity, or rate)
  <gstin:XX...>  = looks like a GSTIN (15-char starting with 2 digits)
  text:XYZ       = literal text shown as-is (truncated to 30 chars)
  null           = empty cell

Sheet: "Sheet1" — 20 rows shown:

Row 0:  ["text:Sam Contech Private Limited", null, null, null, null, null, null, null, null, null, null]
Row 1:  ["text:5th Floor Sapphire 83 Sector-83", null, null, null, null, null, null, null, null, null, null]
Row 2:  [null, null, null, null, null, null, null, null, null, null, null]
Row 3:  ["text:GSTR-3B - Voucher Register", null, null, null, null, null, null, null, null, null, null]
Row 4:  ["text:1-Mar-26 to 31-Mar-26", null, null, null, null, null, null, null, null, null, null]
Row 5:  ["text:GST Registration:", "text:06ABOCS6661H1ZV", null, null, null, null, null, null, null, null, null]
Row 6:  ["text:Vouchers of:", "text:All other Input Tax Credit", null, null, null, null, null, null, null, null, null]
Row 7:  ["text:Date", "text:Particulars", "text:Vch Type", "text:Vch No.", "text:Taxable", "text:IGST", "text:CGST", "text:SGST/UTGST", "text:Cess", "text:Tax Amount", "text:Cess", "text:Tax Amount"]
Row 8:  [null, null, null, null, "text:Amount", null, null, null, null, null, null, null]
Row 9:  ["<date>", "text:Wonder Cement Limited", "text:Purchase", "text:RJN0112600000609", "<num>", "<num>", "<num>", "<num>", "<num>", "<num>", "<num>", "<num>"]
Row 10: ["<date>", "text:AKG Shuttering Private Limited", "text:Journal", "text:922", "<num>", null, "<num>", "<num>", null, "<num>", null, "<num>"]
Row 11: ["<date>", "text:AMAN CARRIERS", "text:Journal", "text:AC/2025-26/373", "<num>", "<num>", null, null, null, "<num>", null, "<num>"]
Row 12: ["<date>", "text:Total", null, null, "<num>", "<num>", "<num>", "<num>", "<num>", "<num>", "<num>", "<num>"]

Respond with JSON only. No prose. No markdown fences.
{
  "best_sheet": "<sheet name containing the purchase register data>",
  "header_row": <0-based row index of the main header row>,
  "data_start_row": <0-based row index of the first data row>,
  "skip_row_signal": "blank_invoice_number | total_in_name_col | end_of_file",
  "company_gstin_location": {"row": <idx>, "col": <idx>},
  "column_map": {
    "date":           <col_index or null>,
    "vendor_name":    <col_index or null>,
    "vendor_gstin":   <col_index or null>,
    "invoice_number": <col_index or null>,
    "taxable":        <col_index or null>,
    "igst":           <col_index or null>,
    "cgst":           <col_index or null>,
    "sgst":           <col_index or null>,
    "cess":           <col_index or null>,
    "total_tax":      <col_index or null>
  },
  "notes": "<observations: split headers, no GSTIN column, total-row pattern, etc.>"
}
```

**What the LLM returns for Sam Contech's Tally ERP9 export:**

```json
{
  "best_sheet": "Sheet1",
  "header_row": 7,
  "data_start_row": 9,
  "skip_row_signal": "blank_invoice_number",
  "company_gstin_location": {"row": 5, "col": 1},
  "column_map": {
    "date":           0,
    "vendor_name":    1,
    "vendor_gstin":   null,
    "invoice_number": 3,
    "taxable":        4,
    "igst":           5,
    "cgst":           6,
    "sgst":           7,
    "cess":           8,
    "total_tax":      9
  },
  "notes": "No GSTIN column. Header split across rows 7-8, row 8 col 4 is continuation 'Amount'. Vch No. (col 3) is Tally internal voucher number used as invoice_number. Skip rows where col 3 is blank (Total row at end)."
}
```

### 4.4 Step 3 — Deterministic row extraction

Once the column map is received, extraction is pure Python. No further LLM involvement.

**The single most important guard in this function:**

```python
# CORRECT — only invoice_number is required
if not inv_num:
    return None

# WRONG — this silently drops every Tally row because vendor_gstin is always ''
if not gstin or not inv_num:
    return None
```

```python
import openpyxl
from pathlib import Path

def extract_pr_records(file_path, sheet_name, data_start_row,
                       col_map, skip_signal, company_gstin_loc=None):
    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    ws = wb[sheet_name]

    # Extract company GSTIN for cross-validation
    company_gstin = ''
    if company_gstin_loc:
        for idx, row in enumerate(ws.iter_rows(values_only=True)):
            if idx == company_gstin_loc['row']:
                company_gstin = str(row[company_gstin_loc['col']] or '').strip()
                break

    records = []
    for absolute_idx, row in enumerate(ws.iter_rows(values_only=True)):
        if absolute_idx < data_start_row:
            continue

        def get(field):
            col_idx = col_map.get(field)
            if col_idx is None or col_idx >= len(row):
                return None
            return row[col_idx]

        inv_num   = str(get('invoice_number') or '').strip()
        vend_name = str(get('vendor_name') or '').strip()

        # Apply the skip signal from the LLM
        if skip_signal == 'blank_invoice_number' and not inv_num:
            continue
        if skip_signal == 'total_in_name_col':
            if 'total' in vend_name.lower() and not inv_num:
                continue
        # Skip completely blank rows regardless
        if not inv_num and not vend_name:
            continue

        invoice_date = parse_date_universal(get('date'))
        if invoice_date is None:
            continue   # unparseable date — skip row, do not crash

        # GSTIN validation — empty string is valid here
        # Rows with empty GSTIN route to Pass 3 in the engine
        gstin_raw = str(get('vendor_gstin') or '').strip().upper()
        vendor_gstin = gstin_raw if GSTIN_RE.match(gstin_raw) else ''

        igst    = parse_amount(get('igst'))
        cgst    = parse_amount(get('cgst'))
        sgst    = parse_amount(get('sgst'))
        cess    = parse_amount(get('cess'))
        taxable = parse_amount(get('taxable'))
        total_tax = igst + cgst + sgst + cess

        # Fallback: some ERPs only export the total, not the breakdown
        if total_tax == Decimal('0'):
            tt = parse_amount(get('total_tax'))
            if tt > Decimal('0'):
                total_tax = tt

        records.append(Invoice(
            source='purchase_register',
            vendor_gstin=vendor_gstin,
            vendor_name=vend_name,
            invoice_number=inv_num,
            invoice_date=invoice_date,
            supply_type='B2B',
            taxable_value=taxable,
            igst=igst, cgst=cgst, sgst=sgst, cess=cess,
            total_tax=total_tax,
            total_value=taxable + total_tax,
            itc_available=True,
            itc_eligible_amount=total_tax,
            is_reverse_charge=False,
            itc_blocked_reason=None,
            filing_date=None,
        ))

    wb.close()
    return records, company_gstin
```

### 4.5 Universal date parser for PR records

PR files have more date format variation than GSTR-2B. This handles all formats encountered in Indian accounting software.

```python
def parse_date_universal(val):
    if val is None:
        return None
    if isinstance(val, bool):
        return None   # bool is subclass of int — must guard before int check
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    # Excel serial integer
    if isinstance(val, (int, float)):
        if val <= 0 or val > 109574:
            return None
        return (date(1899, 12, 30) + timedelta(days=int(val)))
    s = str(val).strip()
    if not s or s.lower() in ('nan', 'none', 'null'):
        return None
    # Numeric string that looks like an Excel serial
    if s.isdigit() and 1 <= int(s) <= 109574:
        return (date(1899, 12, 30) + timedelta(days=int(s)))
    # Compact YYYYMMDD
    if re.match(r'^\d{8}$', s):
        try:
            return date(int(s[:4]), int(s[4:6]), int(s[6:8]))
        except ValueError:
            pass
    # All string formats seen in Indian accounting software
    for fmt in (
        '%d/%m/%Y', '%d-%m-%Y', '%Y-%m-%d',
        '%d/%m/%y', '%d-%m-%y',
        '%d-%b-%Y', '%d/%b/%Y',
        '%d-%b-%y', '%d/%b/%y',
        '%d %b %Y', '%d %B %Y',
        '%m/%d/%Y',   # QuickBooks US format (rare)
    ):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    # Final fallback — dateutil with dayfirst=True for Indian convention
    try:
        return dateutil_parser.parse(s, dayfirst=True).date()
    except Exception:
        return None
```

### 4.6 CSV purchase registers

Some clients export CSV. Tally CSV always has a UTF-8 BOM.

```python
import csv
import io

def parse_pr_csv(file_path, col_map, data_start_row):
    raw_bytes = Path(file_path).read_bytes()
    # Strip UTF-8 BOM (bytes EF BB BF) — Tally CSV exports always include this
    if raw_bytes.startswith(b'\xef\xbb\xbf'):
        raw_bytes = raw_bytes[3:]
    content = raw_bytes.decode('utf-8', errors='replace')

    reader = csv.reader(io.StringIO(content))
    records = []

    for absolute_idx, row in enumerate(reader):
        if absolute_idx < data_start_row:
            continue

        def get(field):
            col_idx = col_map.get(field)
            if col_idx is None or col_idx >= len(row):
                return None
            v = row[col_idx].strip()
            return v if v else None

        inv_num   = str(get('invoice_number') or '').strip()
        vend_name = str(get('vendor_name') or '').strip()
        if not inv_num:
            continue
        invoice_date = parse_date_universal(get('date'))
        if invoice_date is None:
            continue
        gstin_raw = str(get('vendor_gstin') or '').strip().upper()
        vendor_gstin = gstin_raw if GSTIN_RE.match(gstin_raw) else ''
        igst    = parse_amount(get('igst'))
        cgst    = parse_amount(get('cgst'))
        sgst    = parse_amount(get('sgst'))
        cess    = parse_amount(get('cess'))
        taxable = parse_amount(get('taxable'))
        total_tax = igst + cgst + sgst + cess
        if total_tax == Decimal('0'):
            tt = parse_amount(get('total_tax'))
            if tt > Decimal('0'):
                total_tax = tt
        records.append(Invoice(
            source='purchase_register',
            vendor_gstin=vendor_gstin, vendor_name=vend_name,
            invoice_number=inv_num, invoice_date=invoice_date,
            supply_type='B2B', taxable_value=taxable,
            igst=igst, cgst=cgst, sgst=sgst, cess=cess,
            total_tax=total_tax, total_value=taxable + total_tax,
            itc_available=True, itc_eligible_amount=total_tax,
            is_reverse_charge=False, itc_blocked_reason=None, filing_date=None,
        ))
    return records
```

---

## Chapter 5 — Invoice Number Normalisation

Called at the start of every matching pass on both sides. Must be identical everywhere.

```python
_NON_ALNUM = re.compile(r'[^A-Z0-9]')

def normalise_invoice_number(raw):
    """
    Strip all non-alphanumeric characters, uppercase, strip leading zeros
    from numeric segments that follow an alpha character.

    The leading-zero strip targets internal segments (INV001 -> INV1)
    NOT the whole string (so "0001" stays until lstrip — it has no alpha prefix).

    Examples from March 2026 actual data:
      "AC/2025-26/373"    -> "AC202526373"
      "AC/2025-26/373"    -> "AC202526373"   <- identical -> Pass 1 MATCHED
      "2025-26/012"       -> "202526012"
      "2025-26/12"        -> "20252612"
        fuzz.ratio("202526012","20252612") ~ 92% -> FUZZY_MATCH in Pass 3 Tier 2
      "RJN0112600000609"  -> "RJN0112600000609"  (R is not 0, unchanged)
      "922"               -> "922"
      "AKG25-26HB1205"    -> "AKG2526HB1205"
        fuzz.ratio("922","AKG2526HB1205") ~ 25% -> Pass 4b only
    """
    stripped = _NON_ALNUM.sub('', raw.strip().upper())
    # Strip leading zeros only from numeric segments that follow an alpha character
    # e.g. "INV001" -> "INV1", but "001" -> "001" (no alpha prefix)
    result = re.sub(r'(?<=[A-Z])0+(?=[1-9])', '', stripped) if stripped else stripped
    return result


from rapidfuzz import fuzz

def fuzzy_invoice_similarity(a, b):
    """
    Character-level similarity after normalisation.
    Use fuzz.ratio, NOT partial_ratio or token_set_ratio.
    Invoice numbers are structured strings — position matters.
    partial_ratio gives misleading scores for short substrings.
    """
    na = normalise_invoice_number(a)
    nb = normalise_invoice_number(b)
    if na == nb:
        return 100.0
    return fuzz.ratio(na, nb)
```

---

## Chapter 6 — Vendor Name Normalisation

Used only in Pass 3 and Pass 4b (no-GSTIN rows). Never used as the sole match criterion.

```python
from rapidfuzz import fuzz as rfuzz

_COMPANY_SUFFIX = re.compile(
    r'\b(?:PVT\.?\s*LTD\.?|PRIVATE\s+LIMITED|PUBLIC\s+LIMITED|LIMITED|LTD\.?'
    r'|CORPORATION|CORP\.?|INC\.?|LLC|LLP|ENTERPRISES?|TRADING'
    r'|TRADERS?|INDUSTRIES|INDUSTRY|SOLUTIONS?|SERVICES?|WORKS?'
    r'|BROTHERS?|BROS?\.?)\b',
    re.IGNORECASE,
)

def normalise_vendor_name(name):
    s = str(name or '').strip().upper()
    s = _COMPANY_SUFFIX.sub(' ', s)        # remove legal suffixes
    s = re.sub(r'[^A-Z0-9\s]', '', s)     # remove punctuation
    return re.sub(r'\s+', ' ', s).strip()  # collapse whitespace

def vendor_name_similarity(a, b):
    """
    token_set_ratio handles word order and subset matching.
    Real examples from March 2026 data:
      "AKG Shuttering Private Limited" vs "AKG Shutterings Pvt. Ltd."
        normalised: "AKG SHUTTERING" vs "AKG SHUTTERINGS"
        token_set_ratio ~ 91%  -- passes 80% gate
      "Wonder Cement Limited" vs "WONDER CEMENT LIMITED"
        normalised: "WONDER CEMENT" vs "WONDER CEMENT"
        100%
      "Ravinder (Tractor Hire)" vs "RAVINDER ENTERPRISES"
        normalised: "RAVINDER TRACTOR HIRE" vs "RAVINDER"
        token_set_ratio ~ 57%  -- fails gate (correctly, different vendors)
    """
    return rfuzz.token_set_ratio(
        normalise_vendor_name(a),
        normalise_vendor_name(b)
    )
```

---

## Chapter 7 — The Matching Engine

### 7.1 Constants

```python
AMOUNT_TOLERANCE       = Decimal('1')   # ₹1 — amounts within ₹1 are "equal"
AMOUNT_PCT_TOLERANCE   = Decimal('2')   # 2% — for Pass 2 fuzzy amount check
DATE_WINDOW_DAYS       = 45             # max calendar-day gap for amount-fallback passes
INV_FUZZY_THRESHOLD    = 90.0           # Pass 2: GSTIN-confirmed rows
INV_EXACT_P3_THRESHOLD = 95.0           # Pass 3 Tier 1: treat as MATCHED
INV_PROB_THRESHOLD     = 80.0           # Pass 3 Tier 2/3 invoice gate
INV_AMOUNT_THRESHOLD   = 85.0           # Pass 4: amount-fallback with invoice check
NAME_THRESHOLD_P3      = 80.0           # Pass 3 name gate
NAME_THRESHOLD_P4B     = 75.0           # Pass 4b name gate (looser, last resort)

def amount_within_pct(a, b, pct=AMOUNT_PCT_TOLERANCE):
    if a == b:
        return True
    larger = max(abs(a), abs(b))
    if larger == Decimal('0'):
        return True
    return abs(a - b) / larger * 100 <= pct
```

### 7.2 Pre-flight: duplicate and GSTIN validation

Runs before any pass. Invalid records are yielded immediately and excluded from matching pools.

```python
def reconcile(pr_records, gstr2b_matchable):
    """
    gstr2b_matchable: B2B + B2BA + DNR + ITC_REVERSAL records only.
    CDNR/CDNA/ISD/IMPG are handled separately in build_itc_summary.
    """

    # --- Detect duplicate invoice numbers in PR ---
    pr_seen = {}          # (normalised_gstin, normalised_inv) -> first index
    pr_duplicates = set()
    for i, pr in enumerate(pr_records):
        key = (pr.vendor_gstin.strip().upper(),
               normalise_invoice_number(pr.invoice_number))
        if key in pr_seen:
            pr_duplicates.add(i)
            pr_duplicates.add(pr_seen[key])
        else:
            pr_seen[key] = i

    results = []
    for i in pr_duplicates:
        pr = pr_records[i]
        results.append({
            'status': 'DUPLICATE_IN_PR',
            'pr': pr, 'gstr2b': None,
            'itc_confirmed': Decimal('0'),
            'itc_at_risk': pr.itc_eligible_amount,
            'itc_pending': Decimal('0'),
            'match_basis': None,
        })

    # --- GSTIN validation ---
    pr_invalid  = set()
    pr_no_gstin = set()  # blank or too-short GSTIN -> routes to Pass 3
    for i, pr in enumerate(pr_records):
        if i in pr_duplicates:
            continue
        raw = pr.vendor_gstin.strip()
        if not raw or len(raw) < 10:
            pr_no_gstin.add(i)  # no GSTIN -> Pass 3
            continue
        if not GSTIN_RE.match(raw):
            pr_invalid.add(i)
            results.append({
                'status': 'GSTIN_INVALID',
                'pr': pr, 'gstr2b': None,
                'itc_confirmed': Decimal('0'),
                'itc_at_risk': pr.itc_eligible_amount,
                'itc_pending': Decimal('0'),
                'match_basis': None,
                'note': f'Invalid GSTIN format: {raw}',
            })

    pr_has_gstin = {
        i for i in range(len(pr_records))
        if i not in pr_duplicates
        and i not in pr_invalid
        and i not in pr_no_gstin
    }

    # --- Build O(1) lookup index for Pass 1 ---
    # B2BA amendment overwrites original B2B if same key — last writer wins
    gstr2b_index = {}
    for j, g in enumerate(gstr2b_matchable):
        key = (
            g.vendor_gstin.strip().upper(),
            normalise_invoice_number(g.invoice_number),
            g.invoice_date,
        )
        gstr2b_index[key] = (j, g)

    pr_done     = set(pr_duplicates) | set(pr_invalid)
    gstr2b_done = set()
```

### 7.3 Pass 1 — Exact match

**Condition:** GSTIN exact + normalised invoice number exact + date exact → `MATCHED`  
**Pool:** `pr_has_gstin` only. O(1) per lookup.

```python
    for i in pr_has_gstin:
        pr = pr_records[i]
        key = (
            pr.vendor_gstin.strip().upper(),
            normalise_invoice_number(pr.invoice_number),
            pr.invoice_date,
        )
        if key in gstr2b_index:
            j, g = gstr2b_index[key]
            pr_done.add(i)
            gstr2b_done.add(j)
            results.append(classify_pair(pr, g, 'MATCHED', 'exact'))
```

### 7.4 Pass 1b — Date mismatch

**Condition:** GSTIN exact + normalised invoice number exact + date **differs** → `DATE_MISMATCH`  
Catches cases where PR records delivery date but supplier files invoice date.

```python
    live_2b = [(j, g) for j, g in enumerate(gstr2b_matchable)
               if j not in gstr2b_done]

    for i in pr_has_gstin:
        if i in pr_done:
            continue
        pr = pr_records[i]
        norm_pr = normalise_invoice_number(pr.invoice_number)
        for j, g in live_2b:
            if g.vendor_gstin.strip().upper() != pr.vendor_gstin.strip().upper():
                continue
            if normalise_invoice_number(g.invoice_number) != norm_pr:
                continue
            if g.invoice_date == pr.invoice_date:
                continue   # same date -> would have been caught in Pass 1
            pr_done.add(i)
            gstr2b_done.add(j)
            live_2b = [(jj, gg) for jj, gg in live_2b if jj != j]
            results.append({
                'status': 'DATE_MISMATCH',
                'pr': pr, 'gstr2b': g,
                'itc_confirmed': Decimal('0'),
                'itc_at_risk': g.total_tax,
                'itc_pending': Decimal('0'),
                'match_basis': 'exact_inv_date_mismatch',
            })
            break
```

### 7.5 Pass 2 — Fuzzy invoice number

**Condition:** GSTIN exact + invoice similarity ≥90% + amount within 2% → `FUZZY_MATCH`  
**No date check** — deliberately excluded. PRs frequently record delivery date; GSTR-2B has invoice date. Excluding date catches real cases like `PT/36/26-27` vs `PT/36/2026-27`.

```python
    live_2b = [(j, g) for j, g in enumerate(gstr2b_matchable)
               if j not in gstr2b_done]

    for i in pr_has_gstin:
        if i in pr_done:
            continue
        pr = pr_records[i]
        best_score, best = 0.0, None

        for j, g in live_2b:
            if g.vendor_gstin.strip().upper() != pr.vendor_gstin.strip().upper():
                continue
            if not amount_within_pct(pr.total_value, g.total_value, AMOUNT_PCT_TOLERANCE):
                continue
            score = fuzzy_invoice_similarity(pr.invoice_number, g.invoice_number)
            if score >= INV_FUZZY_THRESHOLD and score > best_score:
                best_score, best = score, (j, g)

        if best:
            j, g = best
            pr_done.add(i)
            gstr2b_done.add(j)
            live_2b = [(jj, gg) for jj, gg in live_2b if jj != j]
            results.append(classify_pair(pr, g, 'FUZZY_MATCH', 'fuzzy_inv'))
```

### 7.6 Pass 3 — Vendor name fallback (no-GSTIN PR rows, three tiers)

**This is the critical pass for Tally ERP9 exports.** Every PR row without a GSTIN comes here. Name similarity gates the match; invoice similarity determines the confidence tier.

```python
    live_2b = [(j, g) for j, g in enumerate(gstr2b_matchable)
               if j not in gstr2b_done]

    for i in pr_no_gstin:
        if i in pr_done:
            continue
        pr = pr_records[i]
        pr_name_norm = normalise_vendor_name(pr.vendor_name or '')
        if not pr_name_norm:
            continue

        best_combined   = 0.0
        best_inv_score  = 0.0
        best_name_score = 0.0
        best = None

        for j, g in live_2b:
            g_name_norm = normalise_vendor_name(g.vendor_name or '')
            if not g_name_norm:
                continue
            # Gate 1: name must pass threshold before invoice is checked
            name_score = rfuzz.token_set_ratio(pr_name_norm, g_name_norm)
            if name_score < NAME_THRESHOLD_P3:
                continue
            # Gate 2: invoice must have minimum similarity
            inv_score = fuzzy_invoice_similarity(pr.invoice_number, g.invoice_number)
            if inv_score < INV_PROB_THRESHOLD:
                continue
            # Rank by combined score when multiple candidates pass both gates
            combined = (name_score + inv_score) / 2
            if combined > best_combined:
                best_combined   = combined
                best_inv_score  = inv_score
                best_name_score = name_score
                best = (j, g)

        if best:
            j, g = best
            pr_done.add(i)
            gstr2b_done.add(j)
            live_2b = [(jj, gg) for jj, gg in live_2b if jj != j]
            amount_diff = abs(pr.total_value - g.total_value)

            # TIER 1 — invoice numbers essentially identical + amounts agree
            # Example: PR "RJN0112600000609", 2B "RJN0112600000609" -> 100% -> MATCHED
            # The only reason this is Pass 3 and not Pass 1 is missing GSTIN in PR.
            if best_inv_score >= INV_EXACT_P3_THRESHOLD and amount_diff <= AMOUNT_TOLERANCE:
                results.append(classify_pair(pr, g, 'MATCHED', 'name_fallback_exact_inv'))

            # TIER 2 — invoice numbers close + amounts within 2%
            # Example: PR "2025-26/012", 2B "2025-26/12" -> ~92% -> FUZZY_MATCH
            elif (best_inv_score >= INV_PROB_THRESHOLD
                  and amount_within_pct(pr.total_value, g.total_value, AMOUNT_PCT_TOLERANCE)):
                results.append(classify_pair(pr, g, 'FUZZY_MATCH', 'name_fallback_fuzzy_inv'))

            # TIER 3 — name anchors match but invoice/amount uncertain -> PROBABLE_MATCH
            # Example: ANAND SINGH in PR with "2025-26/012" vs completely different
            #          invoice format in 2B
            else:
                results.append({
                    'status': 'PROBABLE_MATCH',
                    'pr': pr, 'gstr2b': g,
                    'itc_confirmed': Decimal('0'),
                    'itc_at_risk': Decimal('0'),
                    'itc_pending': g.itc_eligible_amount,
                    'match_basis': 'name_fallback',
                    'name_similarity_pct': round(best_name_score, 1),
                    'inv_similarity_pct':  round(best_inv_score, 1),
                })
```

### 7.7 Pass 4 — Amount fallback with invoice check (GSTIN rows)

**Condition:** GSTIN exact + amount within ₹1 + date within 45 days + invoice similarity ≥85% → `PROBABLE_MATCH`

```python
    live_2b = [(j, g) for j, g in enumerate(gstr2b_matchable)
               if j not in gstr2b_done]

    for i in pr_has_gstin:
        if i in pr_done:
            continue
        pr = pr_records[i]
        best_score, best_days, best = 0.0, 999, None

        for j, g in live_2b:
            if g.vendor_gstin.strip().upper() != pr.vendor_gstin.strip().upper():
                continue
            if abs(pr.total_value - g.total_value) > AMOUNT_TOLERANCE:
                continue
            d = abs((pr.invoice_date - g.invoice_date).days)
            if d > DATE_WINDOW_DAYS:
                continue
            score = fuzzy_invoice_similarity(pr.invoice_number, g.invoice_number)
            if score >= INV_AMOUNT_THRESHOLD and d < best_days:
                best_score, best_days, best = score, d, (j, g)

        if best:
            j, g = best
            pr_done.add(i)
            gstr2b_done.add(j)
            live_2b = [(jj, gg) for jj, gg in live_2b if jj != j]
            results.append({
                'status': 'PROBABLE_MATCH',
                'pr': pr, 'gstr2b': g,
                'itc_confirmed': Decimal('0'),
                'itc_at_risk': Decimal('0'),
                'itc_pending': g.itc_eligible_amount,
                'match_basis': 'amount_fallback',
            })
```

### 7.8 Pass 4b — Amount-only fallback (no invoice similarity check)

Handles the **AKG Shuttering case**: PR has Tally internal voucher `922`, GSTR-2B has supplier invoice `AKG25-26HB1205`. `fuzzy_invoice_similarity("922","AKG2526HB1205") ~ 25%` — no invoice-based pass can reach this. Match on vendor identity + amount + date only.

Two sub-cases in one loop:
- **(a) PR has GSTIN:** GSTIN equality as identity gate
- **(b) PR has no GSTIN:** vendor name similarity ≥75% as identity gate

```python
    live_2b = [(j, g) for j, g in enumerate(gstr2b_matchable)
               if j not in gstr2b_done]

    for i, pr in enumerate(pr_records):
        if i in pr_done:
            continue

        is_no_gstin  = i in pr_no_gstin
        best_days, best = 999, None
        pr_name_norm = ''

        if is_no_gstin:
            pr_name_norm = normalise_vendor_name(pr.vendor_name or '')
            if not pr_name_norm:
                continue

        for j, g in live_2b:
            # Identity gate
            if is_no_gstin:
                g_name_norm = normalise_vendor_name(g.vendor_name or '')
                if rfuzz.token_set_ratio(pr_name_norm, g_name_norm) < NAME_THRESHOLD_P4B:
                    continue
            else:
                if g.vendor_gstin.strip().upper() != pr.vendor_gstin.strip().upper():
                    continue
            # Amount gate
            if abs(pr.total_value - g.total_value) > AMOUNT_TOLERANCE:
                continue
            # Date gate
            d = abs((pr.invoice_date - g.invoice_date).days)
            if d > DATE_WINDOW_DAYS:
                continue
            if d < best_days:
                best_days, best = d, (j, g)

        if best:
            j, g = best
            pr_done.add(i)
            gstr2b_done.add(j)
            live_2b = [(jj, gg) for jj, gg in live_2b if jj != j]
            results.append({
                'status': 'PROBABLE_MATCH',
                'pr': pr, 'gstr2b': g,
                'itc_confirmed': Decimal('0'),
                'itc_at_risk': Decimal('0'),
                'itc_pending': g.itc_eligible_amount,
                'match_basis': 'amount_name_only' if is_no_gstin else 'amount_gstin_only',
                'note': (
                    'Tally voucher number vs supplier invoice number — confirm with vendor'
                    if is_no_gstin else
                    'Invoice number format mismatch — confirmed by amount + GSTIN'
                ),
            })
```

### 7.9 Collect unmatched records

```python
    # PR rows that fell through every pass
    for i, pr in enumerate(pr_records):
        if i not in pr_done:
            results.append({
                'status': 'IN_PR_NOT_2B',
                'pr': pr, 'gstr2b': None,
                'itc_confirmed': Decimal('0'),
                'itc_at_risk': pr.itc_eligible_amount,
                'itc_pending': Decimal('0'),
                'match_basis': None,
                'note': 'Supplier has not filed this invoice in GSTR-1',
            })

    # GSTR-2B rows that were never claimed by any PR row
    for j, g in enumerate(gstr2b_matchable):
        if j not in gstr2b_done:
            results.append({
                'status': 'IN_2B_NOT_PR',
                'pr': None, 'gstr2b': g,
                'itc_confirmed': Decimal('0'),
                'itc_at_risk': Decimal('0'),
                'itc_pending': Decimal('0'),
                'match_basis': None,
                'note': 'Invoice in GSTR-2B but not booked in Purchase Register',
            })

    return results
```

---

## Chapter 8 — Pair Classifier

Called once a PR row and GSTR-2B row are paired. Determines final status and ITC amounts.

```python
def classify_pair(pr, g, base_status, match_basis):
    """
    Priority order — first match wins:
    1. Reverse charge   — separate liability, different ITC treatment
    2. ITC blocked      — invoice matched but portal says cannot claim
    3. Amount mismatch  — invoices matched but GST amounts differ
    4. Partial ITC      — elgblitc < total_tax (portal granted less than full)
    5. Clean match      — return base_status with confirmed ITC
    """

    # Priority 1: Reverse charge
    if g.is_reverse_charge:
        return {
            'status': 'REVERSE_CHARGE',
            'pr': pr, 'gstr2b': g,
            'itc_confirmed': Decimal('0'),
            'itc_at_risk': Decimal('0'),
            'itc_pending': Decimal('0'),
            'match_basis': match_basis,
            'action': 'Pay tax in cash under RCM. Claim ITC in the same return after payment.',
        }

    # Priority 2: ITC blocked at portal level
    if not g.itc_available:
        return {
            'status': 'ITC_BLOCKED',
            'pr': pr, 'gstr2b': g,
            'itc_confirmed': Decimal('0'),
            'itc_at_risk': g.total_tax,
            'itc_pending': Decimal('0'),
            'match_basis': match_basis,
            'blocked_reason': g.itc_blocked_reason or 'Not specified by portal',
        }

    # Priority 3: Amount mismatch — only for MATCHED/FUZZY_MATCH
    # PROBABLE_MATCH already implies uncertainty — do not double-flag
    if base_status in ('MATCHED', 'FUZZY_MATCH'):
        diff = abs(pr.total_tax - g.total_tax)
        if diff > AMOUNT_TOLERANCE:
            return {
                'status': 'AMOUNT_MISMATCH',
                'pr': pr, 'gstr2b': g,
                'itc_confirmed': Decimal('0'),
                'itc_at_risk': g.total_tax,
                'itc_pending': Decimal('0'),
                'match_basis': match_basis,
                'pr_total_tax': pr.total_tax,
                'gstr2b_total_tax': g.total_tax,
                'difference': diff,
                'action': 'Obtain original invoice. Correct PR. Claim GSTR-2B figure.',
            }

    # Priority 4: Partial ITC — portal confirmed less than full tax
    # Occurs when elgblitc < total_tax in JSON (diffprcnt applies)
    if g.itc_eligible_amount < g.total_tax:
        return {
            'status': 'PARTIAL_ITC',
            'pr': pr, 'gstr2b': g,
            'itc_confirmed': g.itc_eligible_amount,
            'itc_at_risk': g.total_tax - g.itc_eligible_amount,
            'itc_pending': Decimal('0'),
            'match_basis': match_basis,
        }

    # Priority 5: Clean match — always use GSTR-2B eligible amount
    eligible = g.itc_eligible_amount

    if base_status in ('MATCHED', 'FUZZY_MATCH'):
        return {
            'status': base_status,
            'pr': pr, 'gstr2b': g,
            'itc_confirmed': eligible,
            'itc_at_risk': Decimal('0'),
            'itc_pending': Decimal('0'),
            'match_basis': match_basis,
        }
    else:   # PROBABLE_MATCH
        return {
            'status': 'PROBABLE_MATCH',
            'pr': pr, 'gstr2b': g,
            'itc_confirmed': Decimal('0'),
            'itc_at_risk': Decimal('0'),
            'itc_pending': eligible,
            'match_basis': match_basis,
        }
```

---

## Chapter 9 — ITC Summary Calculation

```python
def build_itc_summary(match_results, cdnr_records):
    """
    cdnr_records: all CDNR/CDNA Invoice objects parsed from GSTR-2B.
    Not matched against PR — applied directly to the ITC pool.
    """

    itc_confirmed = sum(r['itc_confirmed'] for r in match_results)
    itc_at_risk   = sum(r['itc_at_risk']   for r in match_results)
    itc_pending   = sum(r['itc_pending']   for r in match_results)

    # CDNR impact — always use supply_type, NEVER itc_available
    # The portal sets itc_available=Yes on valid credit notes, meaning the
    # reduction IS applicable. Using itc_available here would invert the sign.
    cdnr_impact = Decimal('0')
    cdnr_detail = []
    for r in cdnr_records:
        is_credit = r.supply_type in ('CDNR', 'CDNA')
        impact = -r.total_tax if is_credit else r.total_tax
        cdnr_impact += impact
        cdnr_detail.append({
            'vendor_gstin': r.vendor_gstin,
            'vendor_name':  r.vendor_name,
            'note_number':  r.invoice_number,
            'note_date':    r.invoice_date,
            'note_type':    'Credit Note' if is_credit else 'Debit Note',
            'itc_impact':   impact,   # negative for credit notes
        })

    # Net safe ITC = confirmed from matches + CDNR adjustments
    # cdnr_impact is negative when credit notes > debit notes
    itc_safe_net = itc_confirmed + cdnr_impact

    return {
        'itc_safe_to_claim':        itc_safe_net,
        'itc_confirmed_gross':      itc_confirmed,
        'cdnr_net_impact':          cdnr_impact,
        'itc_pending_confirmation': itc_pending,
        'itc_at_risk':              itc_at_risk,
        'cdnr_notes':               cdnr_detail,
        'matched_count':            sum(1 for r in match_results if r['status'] == 'MATCHED'),
        'fuzzy_match_count':        sum(1 for r in match_results if r['status'] == 'FUZZY_MATCH'),
        'probable_match_count':     sum(1 for r in match_results if r['status'] == 'PROBABLE_MATCH'),
        'in_pr_not_2b_count':       sum(1 for r in match_results if r['status'] == 'IN_PR_NOT_2B'),
        'in_2b_not_pr_count':       sum(1 for r in match_results if r['status'] == 'IN_2B_NOT_PR'),
        'amount_mismatch_count':    sum(1 for r in match_results if r['status'] == 'AMOUNT_MISMATCH'),
        'date_mismatch_count':      sum(1 for r in match_results if r['status'] == 'DATE_MISMATCH'),
        'itc_blocked_count':        sum(1 for r in match_results if r['status'] == 'ITC_BLOCKED'),
        'reverse_charge_count':     sum(1 for r in match_results if r['status'] == 'REVERSE_CHARGE'),
        'duplicate_in_pr_count':    sum(1 for r in match_results if r['status'] == 'DUPLICATE_IN_PR'),
        'gstin_invalid_count':      sum(1 for r in match_results if r['status'] == 'GSTIN_INVALID'),
    }
```

---

## Chapter 10 — Anomaly Detection

Run after matching. Produces warnings — does not affect match results.

```python
from calendar import monthrange

def detect_anomalies(gstr2b_all, pr_records, period_year, period_month):
    anomalies = []

    period_start = date(period_year, period_month, 1)
    period_end   = date(period_year, period_month,
                        monthrange(period_year, period_month)[1])

    # 1. Out-of-period invoices appearing in GSTR-2B
    for r in gstr2b_all:
        if r.invoice_date and r.invoice_date < period_start:
            months_old = ((period_year - r.invoice_date.year) * 12
                          + (period_month - r.invoice_date.month))
            if months_old > 1:
                anomalies.append({
                    'type': 'OUT_OF_PERIOD',
                    'severity': 'HIGH' if months_old > 3 else 'MEDIUM',
                    'vendor': r.vendor_name,
                    'gstin': r.vendor_gstin,
                    'invoice_number': r.invoice_number,
                    'invoice_date': str(r.invoice_date),
                    'months_old': months_old,
                })

    # 2. Duplicate invoice numbers within same GSTIN in GSTR-2B
    seen = {}
    for r in gstr2b_all:
        key = (r.vendor_gstin.upper(), r.invoice_number.upper())
        if key in seen:
            anomalies.append({
                'type': 'DUPLICATE_INV_2B',
                'severity': 'HIGH',
                'vendor': r.vendor_name,
                'gstin': r.vendor_gstin,
                'invoice_number': r.invoice_number,
            })
        else:
            seen[key] = r

    # 3. Duplicate voucher numbers in PR
    pr_vch_seen = {}
    for r in pr_records:
        key = r.invoice_number.upper()
        if key in pr_vch_seen:
            anomalies.append({
                'type': 'DUPLICATE_VCH_PR',
                'severity': 'MEDIUM',
                'vendor': r.vendor_name,
                'invoice_number': r.invoice_number,
            })
        else:
            pr_vch_seen[key] = True

    return anomalies
```

---

## Chapter 11 — Main Entry Point

```python
import json
from pathlib import Path

def run_reconciliation(gstr2b_path, pr_path, llm_column_detect_fn,
                       period_year, period_month):
    """
    gstr2b_path:           Path to .xlsx or .json
    pr_path:               Path to .xlsx or .csv (any format)
    llm_column_detect_fn:  callable(preview: dict) -> col_map_result: dict
                           One LLM call. Receives type hints only, zero amounts.
    period_year, period_month: int — for anomaly detection date range
    """

    # Step 1: Parse GSTR-2B
    gstr2b_path = Path(gstr2b_path)
    if gstr2b_path.suffix.lower() in ('.xlsx', '.xls'):
        gstr2b_all = parse_gstr2b_excel(gstr2b_path)
    else:
        with open(gstr2b_path, encoding='utf-8-sig') as f:
            root = json.load(f)
        version    = detect_schema_version(root)
        doc        = get_doc_section(root, version)
        gstr2b_all = (
            parse_b2b_json(doc.get('b2b') or []) +
            parse_b2ba_json(doc.get('b2ba') or []) +
            parse_cdnr_json(doc.get('cdnr') or []) +
            parse_cdna_json(doc.get('cdna') or [])
        )

    # Separate by type
    matchable_types  = {'B2B', 'B2BA', 'DNR', 'ITC_REVERSAL'}
    cdnr_types       = {'CDNR', 'CDNA'}
    gstr2b_matchable = [r for r in gstr2b_all if r.supply_type in matchable_types]
    cdnr_records     = [r for r in gstr2b_all if r.supply_type in cdnr_types]
    # ISD and IMPG are not matched against PR — surfaced separately in output

    # Step 2: Parse Purchase Register
    pr_path = Path(pr_path)
    preview = build_pr_preview(pr_path)          # type hints only — no amounts
    col_map_result = llm_column_detect_fn(preview)  # one LLM call
    if col_map_result is None:
        raise ValueError('LLM could not detect purchase register column layout')

    if pr_path.suffix.lower() == '.csv':
        pr_records    = parse_pr_csv(pr_path,
                                     col_map_result['column_map'],
                                     col_map_result['data_start_row'])
        company_gstin = ''
    else:
        pr_records, company_gstin = extract_pr_records(
            pr_path,
            col_map_result['best_sheet'],
            col_map_result['data_start_row'],
            col_map_result['column_map'],
            col_map_result['skip_row_signal'],
            col_map_result.get('company_gstin_location'),
        )

    # Step 3: Run matching engine
    match_results = reconcile(pr_records, gstr2b_matchable)

    # Step 4: Build ITC summary
    itc_summary = build_itc_summary(match_results, cdnr_records)

    # Step 5: Detect anomalies
    anomalies = detect_anomalies(gstr2b_all, pr_records, period_year, period_month)

    return {
        'match_results':  match_results,
        'itc_summary':    itc_summary,
        'cdnr_notes':     itc_summary['cdnr_notes'],
        'anomalies':      anomalies,
        'company_gstin':  company_gstin,
        'pr_count':       len(pr_records),
        'gstr2b_count':   len(gstr2b_matchable),
        'cdnr_count':     len(cdnr_records),
    }
```

---

## Chapter 12 — LLM Division of Labour

| LLM does | LLM never does |
|---|---|
| Reads type-hinted PR preview (no amounts) | Reads financial amounts |
| Identifies column positions and header rows | Computes ITC |
| Detects split headers, merged cells, no-GSTIN layouts | Makes matching decisions |
| Returns a JSON column map | Sees invoice numbers being matched |
| Writes plain-English summary from pre-computed numbers | Generates any numbers |
| Drafts vendor chase messages using figures injected as strings | Decides which vendor to chase |

The LLM is a **structure detector** at the start and a **prose writer** at the end. Every financial computation in the middle is deterministic Python.

---

## Chapter 13 — Validation Numbers (Ground Truth — March 2026)

Run your implementation against these two files and verify exactly these numbers. The right-hand column tells you which chapter to debug if a number is wrong.

| Metric | Expected | If wrong — check |
|---|---|---|
| GSTR-2B B2B records parsed | 160 | Ch 2.1 `find_data_start`, Ch 2.3 column mapping |
| PR records parsed | 157 | Ch 4.4 guard must be `if not inv_num` only |
| CDNR credit notes | 4 (all Wonder Cement) | Ch 2.5, Ch 3.5 |
| MATCHED | ~130 | Ch 7.3 Pass 1 + Ch 7.6 Tier 1 |
| FUZZY_MATCH | ~10 | Ch 7.5 Pass 2 + Ch 7.6 Tier 2 |
| PROBABLE_MATCH | ~8 | Ch 7.6 Tier 3 + Ch 7.8 Pass 4b |
| IN_PR_NOT_2B | ~7 | Ch 7.9 |
| IN_2B_NOT_PR | ~11 | Ch 7.9 |
| ITC Confirmed gross | ₹15,94,553.97 | Ch 8 `classify_pair` priority 5 |
| CDNR net impact | −₹1,741.55 | Ch 9 `is_credit = r.supply_type in ('CDNR','CDNA')` |
| ITC Safe to Claim net | ₹15,92,812.42 | Ch 9 `itc_safe_net = itc_confirmed + cdnr_impact` |
| ITC At Risk | ~₹6,28,957 | Ch 9 sum of itc_at_risk |
| ITC Pending Confirmation | ~₹6,00,000 | Ch 9 sum of itc_pending |

**Most common failure modes:**

| Symptom | Root cause | Fix |
|---|---|---|
| PR records = 0 | Guard is `if not gstin or not inv_num` | Change to `if not inv_num` only |
| ITC Safe is negative | CDNR `is_credit` uses `itc_available` | Use `r.supply_type in ('CDNR','CDNA')` |
| All PR matches are PROBABLE_MATCH | Pass 3 always emits PROBABLE_MATCH | Add the three-tier check in Ch 7.6 |
| Vendor GSTIN column shows ITC amounts | `_gstin()` reads `pr_ref` before `gstr2b_ref` | Read `gstr2b_ref` first |
| AKG Shuttering goes to IN_PR_NOT_2B | Pass 4b GSTIN check skips no-GSTIN rows | Add sub-case (b) in Ch 7.8 |
| `bool` values crash date parsing | No `isinstance(val, bool)` guard | Add bool guard before int check |
