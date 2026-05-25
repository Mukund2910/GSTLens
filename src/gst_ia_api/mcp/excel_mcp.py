"""Excel Output MCP — creates a formatted 4-sheet workbook after reconciliation.

Sheets:
  1. Summary      — ITC totals, confidence level
  2. Match Results — Green/Red/Yellow conditional formatting by match status
  3. Vendor Risk  — Risk tier table
  4. Action Items — Prioritised list with deadlines

Output: bytes (openpyxl workbook serialised to BytesIO).
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Any

# Colour palette for conditional formatting
_GREEN  = 'FF92D050'   # MATCHED
_YELLOW = 'FFFFEB9C'   # FUZZY / PROBABLE
_RED    = 'FFFF0000'   # IN_PR_NOT_2B, IN_2B_NOT_PR, AMOUNT_MISMATCH, etc.

_MATCH_STATUS_COLOURS: dict[str, str] = {
    'MATCHED':         _GREEN,
    'FUZZY_MATCH':     _GREEN,
    'PROBABLE_MATCH':  _YELLOW,
    'IN_PR_NOT_2B':    _RED,
    'IN_2B_NOT_PR':    _RED,
    'AMOUNT_MISMATCH': _RED,
    'DATE_MISMATCH':   _YELLOW,
    'GSTIN_INVALID':   _RED,
    'DUPLICATE_IN_PR': _RED,
    'REVERSE_CHARGE':  _YELLOW,
    'ITC_BLOCKED':     _RED,
    'PARTIAL_ITC':     _YELLOW,
    'DIFF_PERCENT':    _YELLOW,
}

SHEET_NAMES = ('Summary', 'Match Results', 'Vendor Risk', 'Action Items')


@dataclass
class Sheet:
    name: str
    data: list[dict]
    conditional_formatting: bool = False


@dataclass
class WorkbookConfig:
    sheets: list[Sheet]
    output_filename: str = 'GST_Reconciliation.xlsx'


class ExcelMCP:
    """Creates a formatted reconciliation workbook using openpyxl."""

    def create_workbook(
        self,
        sheets: list[Sheet],
        output_filename: str = 'GST_Reconciliation.xlsx',
    ) -> bytes:
        """Build and serialise the workbook; return raw bytes.

        Args:
            sheets:          Ordered list of Sheet objects (must include all 4).
            output_filename: Stored on the workbook properties (not used for
                             actual file I/O — caller decides where to save).
        """
        import openpyxl
        from openpyxl.styles import Font, PatternFill
        from openpyxl.formatting.rule import CellIsRule

        wb = openpyxl.Workbook()
        # Remove default empty sheet
        if wb.active and wb.active.title == 'Sheet':
            wb.remove(wb.active)

        for sheet in sheets:
            ws = wb.create_sheet(title=sheet.name)
            if not sheet.data:
                continue

            # Write header row
            headers = list(sheet.data[0].keys())
            for col_idx, header in enumerate(headers, start=1):
                cell = ws.cell(row=1, column=col_idx, value=header)
                cell.font = Font(bold=True)

            # Write data rows
            for row_idx, record in enumerate(sheet.data, start=2):
                for col_idx, key in enumerate(headers, start=1):
                    ws.cell(row=row_idx, column=col_idx, value=record.get(key))

            # Conditional formatting on Match Results sheet
            if sheet.conditional_formatting and sheet.name == 'Match Results':
                _apply_match_status_formatting(ws, len(sheet.data))

        wb.properties.title = output_filename

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()


def _apply_match_status_formatting(ws: Any, data_row_count: int) -> None:
    """Apply green/yellow/red fill based on match_status column value."""
    from openpyxl.styles import PatternFill
    from openpyxl.formatting.rule import CellIsRule

    # Find the column index for 'match_status'
    status_col: str | None = None
    for cell in ws[1]:
        if cell.value == 'match_status':
            status_col = cell.column_letter
            break
    if status_col is None:
        return

    data_range = f'{status_col}2:{status_col}{data_row_count + 1}'

    for status, hex_colour in _MATCH_STATUS_COLOURS.items():
        fill = PatternFill(start_color=hex_colour, end_color=hex_colour, fill_type='solid')
        rule = CellIsRule(operator='equal', formula=[f'"{status}"'], fill=fill)
        ws.conditional_formatting.add(data_range, rule)
