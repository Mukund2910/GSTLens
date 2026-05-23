from __future__ import annotations

import json
from pathlib import Path

# Magic-byte signatures for binary formats
_MAGIC: list[tuple[bytes, str]] = [
    (b'PK\x03\x04', 'xlsx'),          # ZIP-based OOXML (xlsx, docx, …)
    (b'\xd0\xcf\x11\xe0', 'xls'),     # OLE2 Compound Document (xls, doc, …)
    (b'%PDF', 'pdf'),                  # PDF
]

_SUPPORTED = frozenset({'xlsx', 'xls', 'csv', 'json', 'pdf'})


def sniff_file_type(path: Path) -> str:
    """Detect file type from magic bytes and content.

    Returns one of: 'xlsx', 'xls', 'pdf', 'json', 'csv', 'unknown'.
    """
    try:
        with path.open('rb') as f:
            header = f.read(8)
    except OSError:
        return 'unknown'

    for magic, file_type in _MAGIC:
        if header.startswith(magic):
            return file_type

    # Text-based types: try UTF-8 decode then classify
    try:
        text = path.read_text(encoding='utf-8-sig').strip()
    except (UnicodeDecodeError, OSError):
        return 'unknown'

    if not text:
        return 'unknown'

    # JSON: must start with { or [
    if text[0] in ('{', '['):
        try:
            json.loads(text)
            return 'json'
        except json.JSONDecodeError:
            return 'unknown'

    return 'csv'


def is_supported_type(path: Path) -> bool:
    return sniff_file_type(path) in _SUPPORTED
