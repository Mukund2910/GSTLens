from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import NamedTuple, Optional

from gst_ia_core.models.request import UnsupportedReason
from gst_ia_core.validation.file_type_sniffer import sniff_file_type

_MAX_FILE_SIZE = 50 * 1024 * 1024  # 50 MB
_JSON_MAX_DEPTH = 10


class CheckResult(NamedTuple):
    passed: bool
    reason: Optional[UnsupportedReason] = None
    detail: str = ''


# ── Check implementations ─────────────────────────────────────────────────────

class MaxFileSizeCheck:
    def __init__(self, max_bytes: int = _MAX_FILE_SIZE) -> None:
        self._max = max_bytes

    def check(self, path: Path) -> CheckResult:
        size = path.stat().st_size
        if size > self._max:
            return CheckResult(
                False,
                UnsupportedReason.FILE_TOO_LARGE,
                f'File size {size:,} bytes exceeds {self._max:,} bytes',
            )
        return CheckResult(True)


class MagicBytesCheck:
    _ALLOWED = frozenset({'xlsx', 'xls', 'csv', 'json', 'pdf'})

    def check(self, path: Path) -> CheckResult:
        detected = sniff_file_type(path)
        if detected not in self._ALLOWED:
            return CheckResult(
                False,
                UnsupportedReason.UNSUPPORTED_FILE_FORMAT,
                f'Unrecognised file type (detected: {detected!r})',
            )
        return CheckResult(True)


class EncryptionCheck:
    def check(self, path: Path) -> CheckResult:
        file_type = sniff_file_type(path)

        if file_type == 'pdf':
            try:
                with path.open('rb') as f:
                    header = f.read(2048)
                if b'/Encrypt' in header:
                    return CheckResult(
                        False,
                        UnsupportedReason.ENCRYPTION_DETECTED,
                        'PDF contains /Encrypt dictionary — password-protected',
                    )
            except OSError:
                pass

        elif file_type == 'xlsx':
            # Encrypted XLSX is still a ZIP but contains an EncryptionInfo stream
            try:
                with zipfile.ZipFile(str(path)) as zf:
                    names = zf.namelist()
                    if 'EncryptionInfo' in names or 'EncryptedPackage' in names:
                        return CheckResult(
                            False,
                            UnsupportedReason.ENCRYPTION_DETECTED,
                            'Excel workbook is password-protected',
                        )
            except (zipfile.BadZipFile, OSError):
                pass

        return CheckResult(True)


class XMLBombCheck:
    def check(self, path: Path) -> CheckResult:
        file_type = sniff_file_type(path)
        if file_type != 'xlsx':
            return CheckResult(True)

        try:
            with zipfile.ZipFile(str(path)) as zf:
                for name in zf.namelist():
                    if not (name.endswith('.xml') or name.endswith('.rels')):
                        continue
                    with zf.open(name) as f:
                        chunk = f.read(8192)
                    if b'<!DOCTYPE' in chunk or b'<!ENTITY' in chunk:
                        return CheckResult(
                            False,
                            UnsupportedReason.UNSUPPORTED_FILE_FORMAT,
                            f'XML bomb pattern (DOCTYPE/ENTITY) found in {name}',
                        )
        except (zipfile.BadZipFile, OSError, KeyError):
            pass

        return CheckResult(True)


class JSONDepthCheck:
    def __init__(self, max_depth: int = _JSON_MAX_DEPTH) -> None:
        self._max = max_depth

    def check(self, path: Path) -> CheckResult:
        file_type = sniff_file_type(path)
        if file_type != 'json':
            return CheckResult(True)

        try:
            text = path.read_text(encoding='utf-8-sig')
            obj = json.loads(text)
        except (OSError, json.JSONDecodeError) as exc:
            return CheckResult(
                False,
                UnsupportedReason.MALFORMED_GSTR_JSON,
                f'Invalid JSON: {exc}',
            )

        depth = _measure_depth(obj)
        if depth > self._max:
            return CheckResult(
                False,
                UnsupportedReason.MALFORMED_GSTR_JSON,
                f'JSON nesting depth {depth} exceeds maximum {self._max}',
            )
        return CheckResult(True)


def _measure_depth(obj: object, current: int = 0) -> int:
    if isinstance(obj, dict):
        if not obj:
            return current
        return max(_measure_depth(v, current + 1) for v in obj.values())
    if isinstance(obj, list):
        if not obj:
            return current
        return max(_measure_depth(item, current + 1) for item in obj)
    return current


# ── Ordered check pipeline (PRD Section 16.5) ─────────────────────────────────

UPLOAD_CHECKS: list = [
    MaxFileSizeCheck(),
    MagicBytesCheck(),
    EncryptionCheck(),
    XMLBombCheck(),
    JSONDepthCheck(),
]


def run_upload_checks(path: Path) -> Optional[tuple[UnsupportedReason, str]]:
    """Run all upload security checks on a single file.

    Returns (UnsupportedReason, detail) on the first failure, or None if all pass.
    """
    for check in UPLOAD_CHECKS:
        result = check.check(path)
        if not result.passed:
            return (result.reason, result.detail)
    return None
