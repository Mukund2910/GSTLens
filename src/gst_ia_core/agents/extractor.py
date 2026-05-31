from __future__ import annotations

import json
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Optional, Protocol, runtime_checkable

from gst_ia_core.parsers.gstr2b_parser import GSTR2BParser
from gst_ia_core.parsers.gstr1_parser import GSTR1Parser
from gst_ia_core.parsers.gstr3b_parser import GSTR3BParser
from gst_ia_core.parsers.notice_pdf_parser import NoticePDFParser
from gst_ia_core.parsers.pr_parser import parse_purchase_register
from gst_ia_core.parsers.pr_invoice import to_invoice_record
from gst_ia_core.state import GraphState


@runtime_checkable
class RedisClient(Protocol):
    def setex(self, key: str, ttl: int, value: bytes) -> None: ...
    def get(self, key: str) -> Optional[bytes]: ...


_RAW_ROW_TTL = 3600  # 1 hour


def _compress(obj: Any) -> bytes:
    return zlib.compress(json.dumps(obj, default=str).encode('utf-8'))


def _redis_key(correlation_id: str, parser: str) -> str:
    return f'raw:{correlation_id}:{parser}'


def _parse_gstr2b(path: Path, tenant_id: str = '', job_id: str = '') -> tuple[str, list[Any], list[str]]:
    parser = GSTR2BParser(tenant_id=tenant_id or 'default', job_id=job_id or 'default')
    records = parser.parse(path)
    warnings: list[str] = []
    return 'gstr2b', [r.model_dump(mode='json') for r in records], warnings


def _parse_pr(path: Path, tenant_id: str = '', job_id: str = '') -> tuple[str, list[Any], list[str]]:
    """Run the production PR pipeline and adapt outputs to legacy InvoiceRecord JSON.

    `parse_purchase_register` emits Invoice dataclasses; the engine still consumes
    InvoiceRecord pydantic models, so we adapt via `to_invoice_record`. Period-aware
    Stage 5 validation is skipped here (extractor has no period context); period
    classification happens downstream against GSTR-2B period.
    """
    result = parse_purchase_register(path)
    tid, jid = (tenant_id or 'default'), (job_id or 'default')
    records = [
        to_invoice_record(inv, tid, jid, i)
        for i, inv in enumerate(result['records'], start=1)
    ]
    warnings = list(result.get('warnings') or [])
    return 'purchase_register', [r.model_dump(mode='json') for r in records], warnings


def _parse_gstr1(path: Path) -> tuple[str, Any, list[str]]:
    parser = GSTR1Parser()
    data = parser.parse_gstr1(path)
    return 'gstr1', data.model_dump(mode='json'), []


def _parse_gstr3b(path: Path) -> tuple[str, Any, list[str]]:
    parser = GSTR3BParser()
    data = parser.parse_gstr3b(path)
    return 'gstr3b', data.model_dump(mode='json'), []


def _parse_notice(path: Path) -> tuple[str, Any, list[str]]:
    parser = NoticePDFParser()
    record = parser.parse(path)
    return 'notice_pdf', record.model_dump(mode='json'), []


class Extractor:
    """Node 3: parallel parse via ThreadPoolExecutor, compressed rows → Redis."""

    def __init__(self, redis_client: RedisClient) -> None:
        self._redis = redis_client

    def run(self, state: GraphState) -> dict:
        parsers_to_run: list[str] = state.get('parsers_to_run', [])
        correlation_id: str = state.get('correlation_id', 'unknown')

        futures_map: dict = {}
        warnings: list[str] = []
        documents_parsed: list[str] = []
        raw_row_keys: dict[str, str] = {}

        with ThreadPoolExecutor(max_workers=4) as executor:
            tenant_id = state.get('tenant_id', '') or ''
            job_id = state.get('correlation_id', '') or ''
            for parser_name in parsers_to_run:
                path = self._path_for(parser_name, state)
                if path is None:
                    warnings.append(f'No path for parser: {parser_name}')
                    continue
                future = executor.submit(self._dispatch, parser_name, path, tenant_id, job_id)
                futures_map[future] = parser_name

            results: dict[str, Any] = {}
            for future in as_completed(futures_map):
                parser_name = futures_map[future]
                try:
                    name, data, w = future.result()
                    warnings.extend(w)
                    documents_parsed.append(name)
                    # Compress and store in Redis
                    key = _redis_key(correlation_id, name)
                    self._redis.setex(key, _RAW_ROW_TTL, _compress(data))
                    raw_row_keys[name] = key
                    results[name] = data
                except Exception as exc:
                    warnings.append(f'{parser_name} parse error: {exc}')
                    return {
                        'extractor_error': f'{parser_name} failed: {exc}',
                        'parsing_warnings': warnings,
                        'documents_parsed': documents_parsed,
                        'raw_row_keys': raw_row_keys,
                    }

        update: dict[str, Any] = {
            'raw_row_keys': raw_row_keys,
            'parsing_warnings': warnings,
            'documents_parsed': documents_parsed,
        }
        if 'gstr2b' in results:
            from gst_ia_core.models.invoice import InvoiceRecord
            update['gstr2b_records'] = [
                InvoiceRecord.model_validate(r) for r in results['gstr2b']
            ]
        if 'purchase_register' in results:
            from gst_ia_core.models.invoice import InvoiceRecord
            update['pr_records'] = [
                InvoiceRecord.model_validate(r) for r in results['purchase_register']
            ]
        if 'gstr1' in results:
            from gst_ia_core.parsers.gstr1_parser import GSTR1Data
            update['gstr1_data'] = GSTR1Data.model_validate(results['gstr1'])
        if 'gstr3b' in results:
            from gst_ia_core.parsers.gstr3b_parser import GSTR3BData
            update['gstr3b_data'] = GSTR3BData.model_validate(results['gstr3b'])
        if 'notice_pdf' in results:
            from gst_ia_core.models.notice import NoticeRecord
            update['notice_record'] = NoticeRecord.model_validate(results['notice_pdf'])

        return update

    @staticmethod
    def _path_for(parser_name: str, state: GraphState) -> Optional[Path]:
        mapping = {
            'gstr2b':             'gstr2b_path',
            'purchase_register':  'purchase_register_path',
            'gstr1':              'gstr1_path',
            'gstr3b':             'gstr3b_path',
            'notice_pdf':         'notice_path',
        }
        key = mapping.get(parser_name)
        return state.get(key) if key else None  # type: ignore[return-value]

    @staticmethod
    def _dispatch(parser_name: str, path: Path, tenant_id: str = '', job_id: str = '') -> tuple[str, Any, list[str]]:
        if parser_name == 'gstr2b':
            return _parse_gstr2b(path, tenant_id, job_id)
        if parser_name == 'purchase_register':
            return _parse_pr(path, tenant_id, job_id)
        if parser_name == 'gstr1':
            return _parse_gstr1(path)
        if parser_name == 'gstr3b':
            return _parse_gstr3b(path)
        if parser_name == 'notice_pdf':
            return _parse_notice(path)
        raise ValueError(f'Unknown parser: {parser_name}')
