from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path

import pytest

from gst_ia_core.models.request import ErrorCode, TaskType, UnsupportedReason
from gst_ia_core.validation.input_validator import InputValidator, ValidatorInput

# ── Helpers ───────────────────────────────────────────────────────────────────

def _validator() -> InputValidator:
    return InputValidator()


def _minimal_gstr2b(gstin: str = '29AAAAC0000A1ZW', fp: str = '032024', invoices: int = 15) -> dict:
    suppliers = []
    if invoices > 0:
        inv_list = [
            {'inum': f'INV{i:03d}', 'idt': '01-03-2024', 'val': 10000, 'itcavl': 'Y', 'inv': []}
            for i in range(invoices)
        ]
        suppliers = [{'ctin': '27AAAAB0000B1ZX', 'inv': inv_list}]
    return {'gstin': gstin, 'fp': fp, 'b2b': suppliers}


def _minimal_gstr1(gstin: str = '29AAAAC0000A1ZW', fp: str = '032024') -> dict:
    return {
        'gstin': gstin,
        'fp': fp,
        'b2b': [{'ctin': '27AAAAB0000B1ZX', 'inv': [
            {'inum': 'INV001', 'idt': '01-03-2024', 'val': 50000,
             'itms': [{'num': 1, 'itm_det': {'txval': 50000, 'iamt': 9000, 'camt': 0, 'samt': 0, 'csamt': 0}}]}
        ]}],
    }


def _write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data), encoding='utf-8')


def _write_xlsx(path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as zf:
        zf.writestr('xl/workbook.xml', '<workbook/>')
    path.write_bytes(buf.getvalue())


def _write_xlsx_encrypted(path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as zf:
        zf.writestr('EncryptionInfo', b'\x00' * 16)
        zf.writestr('EncryptedPackage', b'\x00' * 16)
    path.write_bytes(buf.getvalue())


def _write_xlsx_xmlbomb(path: Path) -> None:
    bomb = b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><root/>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as zf:
        zf.writestr('xl/workbook.xml', bomb)
    path.write_bytes(buf.getvalue())


def _write_pdf(path: Path, encrypted: bool = False) -> None:
    header = b'%PDF-1.4\n'
    if encrypted:
        header += b'/Encrypt << /Filter /Standard >>\n'
    path.write_bytes(header + b'%EOF\n')


# ── 1. OUT_OF_DOMAIN ─────────────────────────────────────────────────────────

class TestOutOfDomain:
    def test_non_gst_query_rejected(self):
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            query_text='what is the weather today',
        )
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.OUT_OF_DOMAIN
        assert result.error_code == ErrorCode.TASK_UNSUPPORTED_OUT_OF_DOMAIN

    def test_gst_query_not_rejected(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        pr = tmp_path / 'pr.json'
        _write_json(gstr2b, _minimal_gstr2b())
        _write_json(pr, {'gstin': '29AAAAC0000A1ZW', 'data': 'something'})
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            query_text='reconcile my gst invoices',
            gstr2b_path=gstr2b,
            purchase_register_path=pr,
        )
        result = _validator().validate(inp)
        assert result.unsupported_reason != UnsupportedReason.OUT_OF_DOMAIN


# ── 2. PORTAL_ACTION_REQUEST ──────────────────────────────────────────────────

class TestPortalActionRequest:
    @pytest.mark.parametrize('text', [
        'file return for march',
        'submit return on portal',
        'pay tax now',
        'file gstr for q1',
        'upload on gstn',
        'e-file my returns',
    ])
    def test_portal_keywords_rejected(self, text):
        inp = ValidatorInput(task=TaskType.GSTR2B_RECONCILE, query_text=text)
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.PORTAL_ACTION_REQUEST
        assert result.error_code == ErrorCode.TASK_UNSUPPORTED_PORTAL_ACTION

    def test_portal_check_precedes_task_ambiguous(self):
        inp = ValidatorInput(task=None, query_text='file my return')
        result = _validator().validate(inp)
        assert result.unsupported_reason == UnsupportedReason.PORTAL_ACTION_REQUEST


# ── 3. ADVICE_REQUEST ────────────────────────────────────────────────────────

class TestAdviceRequest:
    @pytest.mark.parametrize('text', [
        'should i claim this itc',
        'is it legal to offset this',
        'can i claim input tax credit',
        'am i eligible for refund',
        'is it advisable to file now',
        'recommend a gst strategy',
    ])
    def test_advice_keywords_rejected(self, text):
        inp = ValidatorInput(task=TaskType.GSTR2B_RECONCILE, query_text=text)
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.ADVICE_REQUEST
        assert result.error_code == ErrorCode.TASK_UNSUPPORTED_ADVICE_REQUEST

    def test_advice_check_precedes_task_ambiguous(self):
        inp = ValidatorInput(task=None, query_text='should i file this gst return')
        result = _validator().validate(inp)
        assert result.unsupported_reason == UnsupportedReason.ADVICE_REQUEST


# ── 4. TASK_AMBIGUOUS ────────────────────────────────────────────────────────

class TestTaskAmbiguous:
    def test_none_task_rejected(self):
        inp = ValidatorInput(task=None)
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.TASK_AMBIGUOUS
        assert result.error_code == ErrorCode.TASK_UNSUPPORTED_AMBIGUOUS

    def test_no_query_and_no_task(self):
        inp = ValidatorInput()
        result = _validator().validate(inp)
        assert result.unsupported_reason == UnsupportedReason.TASK_AMBIGUOUS


# ── 5. MISSING_REQUIRED_INPUT ────────────────────────────────────────────────

class TestMissingRequiredInput:
    def test_reconcile_missing_both_files(self):
        inp = ValidatorInput(task=TaskType.GSTR2B_RECONCILE)
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.MISSING_REQUIRED_INPUT
        assert result.error_code == ErrorCode.TASK_UNSUPPORTED_MISSING_INPUT

    def test_reconcile_missing_pr(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        _write_json(gstr2b, _minimal_gstr2b())
        inp = ValidatorInput(task=TaskType.GSTR2B_RECONCILE, gstr2b_path=gstr2b)
        result = _validator().validate(inp)
        assert result.unsupported_reason == UnsupportedReason.MISSING_REQUIRED_INPUT

    def test_filing_check_missing_gstr3b(self, tmp_path):
        gstr1 = tmp_path / 'gstr1.json'
        _write_json(gstr1, _minimal_gstr1())
        inp = ValidatorInput(task=TaskType.FILING_CONSISTENCY_CHECK, gstr1_path=gstr1)
        result = _validator().validate(inp)
        assert result.unsupported_reason == UnsupportedReason.MISSING_REQUIRED_INPUT

    def test_notice_draft_missing_notice(self):
        inp = ValidatorInput(task=TaskType.NOTICE_RESPONSE_DRAFT)
        result = _validator().validate(inp)
        assert result.unsupported_reason == UnsupportedReason.MISSING_REQUIRED_INPUT

    def test_nonexistent_path_treated_as_missing(self, tmp_path):
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=tmp_path / 'nonexistent.json',
            purchase_register_path=tmp_path / 'pr.json',
        )
        result = _validator().validate(inp)
        assert result.unsupported_reason == UnsupportedReason.MISSING_REQUIRED_INPUT


# ── 6. FILE_TOO_LARGE ────────────────────────────────────────────────────────

class TestFileTooLarge:
    def test_oversized_file_rejected(self, tmp_path, monkeypatch):
        large = tmp_path / 'gstr2b.json'
        _write_json(large, _minimal_gstr2b())
        import os
        original_stat = os.stat

        def fake_stat(path, *args, **kwargs):
            result = original_stat(path, *args, **kwargs)
            if str(path) == str(large):
                class FakeStat:
                    st_size = 51 * 1024 * 1024  # 51 MB
                    def __getattr__(self, name):
                        return getattr(result, name)
                return FakeStat()
            return result

        monkeypatch.setattr('os.stat', fake_stat)

        pr = tmp_path / 'pr.json'
        _write_json(pr, {'data': 'x'})
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=large,
            purchase_register_path=pr,
        )
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.FILE_TOO_LARGE
        assert result.error_code == ErrorCode.TASK_UNSUPPORTED_FILE_TOO_LARGE


# ── 7. UNSUPPORTED_FILE_FORMAT ───────────────────────────────────────────────

class TestUnsupportedFileFormat:
    def test_binary_garbage_rejected(self, tmp_path):
        bad = tmp_path / 'gstr2b.bin'
        # \x80-\xBF are UTF-8 continuation bytes — invalid at sequence start
        bad.write_bytes(b'\x80\x81\x82\x83\x84\x85\x86\x87\x88')
        pr = tmp_path / 'pr.json'
        _write_json(pr, {'data': 'x'})
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=bad,
            purchase_register_path=pr,
        )
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.UNSUPPORTED_FILE_FORMAT
        assert result.error_code == ErrorCode.TASK_UNSUPPORTED_FILE_FORMAT

    def test_xml_bomb_in_xlsx_rejected(self, tmp_path):
        bad_xlsx = tmp_path / 'gstr2b.xlsx'
        _write_xlsx_xmlbomb(bad_xlsx)
        pr = tmp_path / 'pr.json'
        _write_json(pr, {'data': 'x'})
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=bad_xlsx,
            purchase_register_path=pr,
        )
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.UNSUPPORTED_FILE_FORMAT


# ── 8. ENCRYPTION_DETECTED ───────────────────────────────────────────────────

class TestEncryptionDetected:
    def test_encrypted_pdf_rejected(self, tmp_path):
        notice = tmp_path / 'notice.pdf'
        _write_pdf(notice, encrypted=True)
        inp = ValidatorInput(
            task=TaskType.NOTICE_RESPONSE_DRAFT,
            notice_path=notice,
        )
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.ENCRYPTION_DETECTED
        assert result.error_code == ErrorCode.TASK_UNSUPPORTED_ENCRYPTED

    def test_encrypted_xlsx_rejected(self, tmp_path):
        enc = tmp_path / 'pr.xlsx'
        _write_xlsx_encrypted(enc)
        gstr2b = tmp_path / 'gstr2b.json'
        _write_json(gstr2b, _minimal_gstr2b())
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=gstr2b,
            purchase_register_path=enc,
        )
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.ENCRYPTION_DETECTED

    def test_plain_pdf_not_rejected(self, tmp_path):
        notice = tmp_path / 'notice.pdf'
        _write_pdf(notice, encrypted=False)
        inp = ValidatorInput(
            task=TaskType.NOTICE_RESPONSE_DRAFT,
            notice_path=notice,
        )
        result = _validator().validate(inp)
        assert result.unsupported_reason != UnsupportedReason.ENCRYPTION_DETECTED


# ── 9. WRONG_FILE_FOR_TASK ───────────────────────────────────────────────────

class TestWrongFileForTask:
    def test_pdf_for_reconcile_rejected(self, tmp_path):
        pdf = tmp_path / 'gstr2b.pdf'
        _write_pdf(pdf)
        pr = tmp_path / 'pr.json'
        _write_json(pr, {'data': 'x'})
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=pdf,
            purchase_register_path=pr,
        )
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.WRONG_FILE_FOR_TASK
        assert result.error_code == ErrorCode.TASK_UNSUPPORTED_WRONG_FILE

    def test_non_pdf_for_notice_rejected(self, tmp_path):
        not_pdf = tmp_path / 'notice.json'
        _write_json(not_pdf, {'gstin': '29AAAAC0000A1ZW', 'data': {}})
        inp = ValidatorInput(
            task=TaskType.NOTICE_RESPONSE_DRAFT,
            notice_path=not_pdf,
        )
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.WRONG_FILE_FOR_TASK

    def test_non_json_for_filing_check_rejected(self, tmp_path):
        xlsx = tmp_path / 'gstr1.xlsx'
        _write_xlsx(xlsx)
        gstr3b = tmp_path / 'gstr3b.json'
        _write_json(gstr3b, {'gstin': '29AAAAC0000A1ZW', 'ret_period': '032024', 'sup_details': {}})
        inp = ValidatorInput(
            task=TaskType.FILING_CONSISTENCY_CHECK,
            gstr1_path=xlsx,
            gstr3b_path=gstr3b,
        )
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.WRONG_FILE_FOR_TASK


# ── 10. MALFORMED_GSTR_JSON ──────────────────────────────────────────────────

class TestMalformedGstrJson:
    def test_json_missing_required_keys_rejected(self, tmp_path):
        bad = tmp_path / 'gstr2b.json'
        bad.write_text('{"random_key": 123}', encoding='utf-8')
        pr = tmp_path / 'pr.csv'
        pr.write_text('header\nrow', encoding='utf-8')
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=bad,
            purchase_register_path=pr,
        )
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.MALFORMED_GSTR_JSON
        assert result.error_code == ErrorCode.TASK_UNSUPPORTED_MALFORMED_JSON

    def test_json_depth_exceeded_rejected(self, tmp_path):
        # Build a JSON object with depth > 10
        nested: dict = {}
        node = nested
        for _ in range(12):
            node['child'] = {}
            node = node['child']
        bad = tmp_path / 'gstr2b.json'
        bad.write_text(json.dumps(nested), encoding='utf-8')
        pr = tmp_path / 'pr.csv'
        pr.write_text('header\nrow', encoding='utf-8')
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=bad,
            purchase_register_path=pr,
        )
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.MALFORMED_GSTR_JSON

    def test_json_with_gstin_key_accepted(self, tmp_path):
        good = tmp_path / 'gstr2b.json'
        _write_json(good, _minimal_gstr2b())
        pr = tmp_path / 'pr.csv'
        pr.write_text('header\nrow', encoding='utf-8')
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=good,
            purchase_register_path=pr,
        )
        result = _validator().validate(inp)
        assert result.unsupported_reason != UnsupportedReason.MALFORMED_GSTR_JSON

    def test_json_with_data_key_accepted(self, tmp_path):
        good = tmp_path / 'gstr2b.json'
        _write_json(good, {'data': {'gstin': '29AAAAC0000A1ZW', 'fp': '032024', 'b2b': []}})
        pr = tmp_path / 'pr.csv'
        pr.write_text('header\nrow', encoding='utf-8')
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=good,
            purchase_register_path=pr,
        )
        result = _validator().validate(inp)
        assert result.unsupported_reason != UnsupportedReason.MALFORMED_GSTR_JSON


# ── 11. PERIOD_MISMATCH ──────────────────────────────────────────────────────

class TestPeriodMismatch:
    def test_different_periods_rejected(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        gstr1 = tmp_path / 'gstr1.json'
        _write_json(gstr2b, {'gstin': '29AAAAC0000A1ZW', 'fp': '032024', 'b2b': []})
        _write_json(gstr1, {'gstin': '29AAAAC0000A1ZW', 'fp': '042024', 'b2b': []})
        inp = ValidatorInput(
            task=TaskType.FILING_CONSISTENCY_CHECK,
            gstr1_path=gstr1,
            gstr3b_path=gstr2b,
        )
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.PERIOD_MISMATCH
        assert result.error_code == ErrorCode.TASK_UNSUPPORTED_PERIOD_MISMATCH

    def test_matching_periods_accepted(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        gstr1 = tmp_path / 'gstr1.json'
        _write_json(gstr2b, {'gstin': '29AAAAC0000A1ZW', 'fp': '032024', 'b2b': []})
        _write_json(gstr1, {'gstin': '29AAAAC0000A1ZW', 'fp': '032024', 'b2b': []})
        inp = ValidatorInput(
            task=TaskType.FILING_CONSISTENCY_CHECK,
            gstr1_path=gstr1,
            gstr3b_path=gstr2b,
        )
        result = _validator().validate(inp)
        assert result.unsupported_reason != UnsupportedReason.PERIOD_MISMATCH

    def test_ret_period_field_also_checked(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        gstr1 = tmp_path / 'gstr1.json'
        _write_json(gstr2b, {'gstin': '29AAAAC0000A1ZW', 'ret_period': '032024', 'b2b': []})
        _write_json(gstr1, {'gstin': '29AAAAC0000A1ZW', 'ret_period': '052024', 'b2b': []})
        inp = ValidatorInput(
            task=TaskType.FILING_CONSISTENCY_CHECK,
            gstr1_path=gstr1,
            gstr3b_path=gstr2b,
        )
        result = _validator().validate(inp)
        assert result.unsupported_reason == UnsupportedReason.PERIOD_MISMATCH


# ── 12. MULTI_GSTIN_CONFLICT ─────────────────────────────────────────────────

class TestMultiGstinConflict:
    def test_different_gstins_rejected(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        gstr1 = tmp_path / 'gstr1.json'
        _write_json(gstr2b, {'gstin': '29AAAAC0000A1ZW', 'fp': '032024', 'b2b': []})
        _write_json(gstr1, {'gstin': '27AAAAB0000B1ZX', 'fp': '032024', 'b2b': []})
        inp = ValidatorInput(
            task=TaskType.FILING_CONSISTENCY_CHECK,
            gstr1_path=gstr1,
            gstr3b_path=gstr2b,
        )
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.MULTI_GSTIN_CONFLICT
        assert result.error_code == ErrorCode.TASK_UNSUPPORTED_MULTI_GSTIN

    def test_matching_gstins_accepted(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        gstr1 = tmp_path / 'gstr1.json'
        _write_json(gstr2b, {'gstin': '29AAAAC0000A1ZW', 'fp': '032024', 'b2b': []})
        _write_json(gstr1, {'gstin': '29AAAAC0000A1ZW', 'fp': '032024', 'b2b': []})
        inp = ValidatorInput(
            task=TaskType.FILING_CONSISTENCY_CHECK,
            gstr1_path=gstr1,
            gstr3b_path=gstr2b,
        )
        result = _validator().validate(inp)
        assert result.unsupported_reason != UnsupportedReason.MULTI_GSTIN_CONFLICT

    def test_gstin_case_insensitive(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        gstr1 = tmp_path / 'gstr1.json'
        _write_json(gstr2b, {'gstin': '29aaaac0000a1zw', 'fp': '032024', 'b2b': []})
        _write_json(gstr1, {'gstin': '29AAAAC0000A1ZW', 'fp': '032024', 'b2b': []})
        inp = ValidatorInput(
            task=TaskType.FILING_CONSISTENCY_CHECK,
            gstr1_path=gstr1,
            gstr3b_path=gstr2b,
        )
        result = _validator().validate(inp)
        assert result.unsupported_reason != UnsupportedReason.MULTI_GSTIN_CONFLICT


# ── 13. INSUFFICIENT_DATA ────────────────────────────────────────────────────

class TestInsufficientData:
    def test_fewer_than_10_invoices_rejected(self, tmp_path):
        data = {
            'gstin': '29AAAAC0000A1ZW', 'fp': '032024',
            'b2b': [{'ctin': '27AAAAB0000B1ZX', 'inv': [
                {'inum': f'INV{i:03d}', 'idt': '01-03-2024', 'val': 1000}
                for i in range(5)
            ]}],
        }
        gstr2b = tmp_path / 'gstr2b.json'
        _write_json(gstr2b, data)
        pr = tmp_path / 'pr.csv'
        pr.write_text('header\nrow', encoding='utf-8')
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=gstr2b,
            purchase_register_path=pr,
        )
        result = _validator().validate(inp)
        assert not result.is_valid
        assert result.unsupported_reason == UnsupportedReason.INSUFFICIENT_DATA
        assert result.error_code == ErrorCode.TASK_UNSUPPORTED_INSUFFICIENT_DATA

    def test_exactly_10_invoices_accepted(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        _write_json(gstr2b, _minimal_gstr2b(invoices=10))
        pr = tmp_path / 'pr.csv'
        pr.write_text('header\nrow', encoding='utf-8')
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=gstr2b,
            purchase_register_path=pr,
        )
        result = _validator().validate(inp)
        assert result.unsupported_reason != UnsupportedReason.INSUFFICIENT_DATA

    def test_zero_invoices_not_rejected(self, tmp_path):
        # Zero invoices: no data to count, does not trigger INSUFFICIENT_DATA
        gstr2b = tmp_path / 'gstr2b.json'
        _write_json(gstr2b, _minimal_gstr2b(invoices=0))
        pr = tmp_path / 'pr.csv'
        pr.write_text('header\nrow', encoding='utf-8')
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=gstr2b,
            purchase_register_path=pr,
        )
        result = _validator().validate(inp)
        assert result.unsupported_reason != UnsupportedReason.INSUFFICIENT_DATA

    def test_invoices_across_multiple_suppliers_summed(self, tmp_path):
        data = {
            'gstin': '29AAAAC0000A1ZW', 'fp': '032024',
            'b2b': [
                {'ctin': '27AAAAB0000B1ZX', 'inv': [
                    {'inum': f'INV{i:03d}', 'idt': '01-03-2024', 'val': 1000}
                    for i in range(3)
                ]},
                {'ctin': '29AAAAC0000A2ZW', 'inv': [
                    {'inum': f'INV{i:03d}', 'idt': '01-03-2024', 'val': 1000}
                    for i in range(4)
                ]},
            ],
        }
        gstr2b = tmp_path / 'gstr2b.json'
        _write_json(gstr2b, data)
        pr = tmp_path / 'pr.csv'
        pr.write_text('header\nrow', encoding='utf-8')
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=gstr2b,
            purchase_register_path=pr,
        )
        result = _validator().validate(inp)
        assert result.unsupported_reason == UnsupportedReason.INSUFFICIENT_DATA


# ── Happy-path: valid input ───────────────────────────────────────────────────

class TestValidInput:
    def test_valid_reconcile_input(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        pr = tmp_path / 'pr.csv'
        _write_json(gstr2b, _minimal_gstr2b())
        pr.write_text('header\nrow', encoding='utf-8')
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=gstr2b,
            purchase_register_path=pr,
        )
        result = _validator().validate(inp)
        assert result.is_valid
        assert result.error_code is None
        assert result.unsupported_reason is None

    def test_valid_notice_draft_input(self, tmp_path):
        notice = tmp_path / 'notice.pdf'
        _write_pdf(notice)
        inp = ValidatorInput(
            task=TaskType.NOTICE_RESPONSE_DRAFT,
            notice_path=notice,
        )
        result = _validator().validate(inp)
        assert result.is_valid


# ── Performance: <200ms ───────────────────────────────────────────────────────

class TestPerformance:
    def test_validation_under_200ms(self, tmp_path):
        gstr2b = tmp_path / 'gstr2b.json'
        pr = tmp_path / 'pr.csv'
        _write_json(gstr2b, _minimal_gstr2b())
        pr.write_text('header\nrow', encoding='utf-8')
        inp = ValidatorInput(
            task=TaskType.GSTR2B_RECONCILE,
            gstr2b_path=gstr2b,
            purchase_register_path=pr,
        )
        v = _validator()

        start = time.perf_counter()
        v.validate(inp)
        elapsed_ms = (time.perf_counter() - start) * 1000

        assert elapsed_ms < 200, f'Validation took {elapsed_ms:.1f}ms (limit: 200ms)'

    def test_failure_path_under_200ms(self):
        inp = ValidatorInput(task=None, query_text='what is weather')
        v = _validator()

        start = time.perf_counter()
        v.validate(inp)
        elapsed_ms = (time.perf_counter() - start) * 1000

        assert elapsed_ms < 200, f'Validation took {elapsed_ms:.1f}ms (limit: 200ms)'


# ── All 13 UnsupportedReasons covered ────────────────────────────────────────

class TestAllReasonsHaveErrorCode:
    def test_all_13_reasons_map_to_error_codes(self, tmp_path):
        from gst_ia_core.validation.input_validator import _REASON_TO_CODE
        assert len(_REASON_TO_CODE) == 13
        for reason in UnsupportedReason:
            assert reason in _REASON_TO_CODE, f'{reason} has no error code mapping'
