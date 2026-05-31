"""Append-only audit logger for GST-IA.

Pre-Phase 18: uses an injectable in-memory store.
Phase 18 will swap the store for a real PostgreSQL connection.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from gst_ia_core.models.audit import AUDIT_EVENT_TYPES, AuditEvent
from gst_ia_api.metrics import audit_events_written_total

logger = logging.getLogger(__name__)

# ── Event type constants ───────────────────────────────────────────────────────

EVENT_FILE_UPLOADED            = 'file.uploaded'
EVENT_FILE_REJECTED            = 'file.rejected'
EVENT_JOB_QUEUED               = 'job.queued'
EVENT_JOB_STARTED              = 'job.started'
EVENT_JOB_COMPLETED            = 'job.completed'
EVENT_JOB_FAILED               = 'job.failed'
EVENT_RESULT_VIEWED            = 'result.viewed'
EVENT_NOTICE_DRAFTED           = 'notice.drafted'
EVENT_NOTICE_FILED             = 'notice.filed'
EVENT_WEBHOOK_FIRED              = 'webhook.fired'
EVENT_WEBHOOK_ATTEMPT_STARTED    = 'webhook.attempt_started'
EVENT_WEBHOOK_DELIVERED          = 'webhook.delivered'
EVENT_WEBHOOK_FAILED             = 'webhook.failed'
EVENT_VENDOR_RISK_CHANGED      = 'vendor.risk_changed'
EVENT_API_KEY_CREATED          = 'api_key.created'
EVENT_TENANT_ISOLATION_VIOLATION = 'tenant_isolation.violation'

ALL_EVENT_TYPES: frozenset[str] = frozenset(AUDIT_EVENT_TYPES)


class AuditLogger:
    """Append-only event logger.

    Stores events in an injected list (pre-Phase 18 in-memory approach).
    Never exposes update or delete operations — immutability by design.
    """

    def __init__(self, store: Optional[list[dict]] = None) -> None:
        self._store: list[dict] = store if store is not None else []

    def log_event(
        self,
        *,
        tenant_id: str,
        actor_id: str,
        event_type: str,
        event_data: dict,
        client_id: Optional[str] = None,
        entity_type: Optional[str] = None,
        entity_id: Optional[str] = None,
        ip_address: Optional[str] = None,
    ) -> AuditEvent:
        """Append one immutable audit event and return it.

        Raises ValueError for unknown event_type — all 15 valid types are
        defined in AUDIT_EVENT_TYPES (models/audit.py).
        """
        if event_type not in ALL_EVENT_TYPES:
            raise ValueError(f'Unknown audit event type: {event_type!r}')

        now = datetime.now(tz=timezone.utc)
        record: dict = {
            'id': uuid.uuid4(),
            'tenant_id': uuid.UUID(tenant_id),
            'client_id': uuid.UUID(client_id) if client_id else None,
            'actor_id': uuid.UUID(actor_id),
            'event_type': event_type,
            'entity_type': entity_type,
            'entity_id': uuid.UUID(entity_id) if entity_id else None,
            'event_data': dict(event_data),
            'ip_address': ip_address,
            'created_at': now,
        }
        self._store.append(record)
        audit_events_written_total.labels(event_type=event_type).inc()
        logger.debug('audit: %s tenant=%s', event_type, tenant_id)
        return AuditEvent(**record)

    def get_events(
        self,
        *,
        tenant_id: str,
        client_id: Optional[str] = None,
        from_dt: Optional[datetime] = None,
        to_dt: Optional[datetime] = None,
    ) -> list[dict]:
        """Return events for a tenant, optionally filtered by client and date range.

        Results are sorted by created_at ascending (oldest first).
        Only events belonging to the requesting tenant are returned.
        """
        tid = uuid.UUID(tenant_id)
        events = [e for e in self._store if e['tenant_id'] == tid]

        if client_id is not None:
            cid = uuid.UUID(client_id)
            events = [e for e in events if e['client_id'] == cid]

        if from_dt is not None:
            # Ensure from_dt is timezone-aware for comparison
            if from_dt.tzinfo is None:
                from_dt = from_dt.replace(tzinfo=timezone.utc)
            events = [e for e in events if e['created_at'] >= from_dt]

        if to_dt is not None:
            if to_dt.tzinfo is None:
                to_dt = to_dt.replace(tzinfo=timezone.utc)
            events = [e for e in events if e['created_at'] <= to_dt]

        return sorted(events, key=lambda e: e['created_at'])


# ── Module-level default logger (replaced by DI in Phase 18) ─────────────────

_default_logger = AuditLogger()


def log_event(
    *,
    tenant_id: str,
    actor_id: str,
    event_type: str,
    event_data: dict,
    client_id: Optional[str] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    ip_address: Optional[str] = None,
    _logger: Optional[AuditLogger] = None,
) -> AuditEvent:
    """Convenience wrapper using the module-level default logger.

    Pass ``_logger`` to inject a test-specific logger instance.
    """
    target = _logger if _logger is not None else _default_logger
    return target.log_event(
        tenant_id=tenant_id,
        actor_id=actor_id,
        event_type=event_type,
        event_data=event_data,
        client_id=client_id,
        entity_type=entity_type,
        entity_id=entity_id,
        ip_address=ip_address,
    )
