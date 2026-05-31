"""Audit trail export router.

GET /audit/export?tenant_id=...&client_id=...&from=YYYY-MM-DD&to=YYYY-MM-DD

Returns an NDJSON stream (one JSON object per line) sorted by created_at.
Tenant-scoped: the caller must supply their own tenant_id; only their events
are returned. Phase 19 JWT middleware will enforce this automatically.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Generator, Optional  # noqa: F401 — Optional used in docstring hints

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse

from gst_ia_api.audit_logger import AuditLogger, _default_logger

router = APIRouter(prefix='/audit', tags=['audit'])


def _serialise_record(record: dict) -> str:
    """Serialise one audit record to a JSON line (UUID and datetime → str)."""
    row = {
        'id': str(record['id']),
        'tenant_id': str(record['tenant_id']),
        'client_id': str(record['client_id']) if record['client_id'] else None,
        'actor_id': str(record['actor_id']),
        'event_type': record['event_type'],
        'entity_type': record['entity_type'],
        'entity_id': str(record['entity_id']) if record['entity_id'] else None,
        'event_data': record['event_data'],
        'ip_address': record['ip_address'],
        'created_at': record['created_at'].isoformat(),
    }
    return json.dumps(row, separators=(',', ':'))


def _ndjson_stream(records: list[dict]) -> Generator[str, None, None]:
    for record in records:
        yield _serialise_record(record) + '\n'


@router.get('/export')
def export_audit(
    tenant_id: str = Query(..., description='Tenant UUID — only this tenant\'s events are returned'),
    client_id: Optional[str] = Query(None, description='Filter by client UUID'),
    from_date: Optional[str] = Query(None, alias='from', description='Inclusive start date YYYY-MM-DD'),
    to_date: Optional[str] = Query(None, alias='to', description='Inclusive end date YYYY-MM-DD'),
) -> StreamingResponse:
    """Stream all audit events for a tenant as NDJSON, sorted by created_at.

    Available for 3 years per regulatory requirement.
    """
    audit = _default_logger

    from_dt: Optional[datetime] = None
    to_dt: Optional[datetime] = None

    if from_date:
        try:
            from_dt = datetime.strptime(from_date, '%Y-%m-%d').replace(tzinfo=timezone.utc)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f'Invalid from date: {from_date!r}. Expected YYYY-MM-DD.',
            )

    if to_date:
        try:
            # to_date is inclusive — extend to end-of-day
            to_dt = datetime.strptime(to_date, '%Y-%m-%d').replace(
                hour=23, minute=59, second=59, tzinfo=timezone.utc
            )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f'Invalid to date: {to_date!r}. Expected YYYY-MM-DD.',
            )

    try:
        records = audit.get_events(
            tenant_id=tenant_id,
            client_id=client_id,
            from_dt=from_dt,
            to_dt=to_dt,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))

    return StreamingResponse(
        _ndjson_stream(records),
        media_type='application/x-ndjson',
        headers={'X-Total-Events': str(len(records))},
    )
