from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel


# All event types that must be logged — used in coverage tests
AUDIT_EVENT_TYPES = {
    'file.uploaded',
    'file.rejected',
    'job.queued',
    'job.started',
    'job.completed',
    'job.failed',
    'result.viewed',
    'notice.drafted',
    'notice.filed',
    'webhook.fired',
    'webhook.attempt_started',
    'webhook.delivered',
    'webhook.failed',
    'vendor.risk_changed',
    'api_key.created',
    'tenant_isolation.violation',
}


class AuditEvent(BaseModel):
    id: UUID
    tenant_id: UUID
    client_id: Optional[UUID] = None
    actor_id: UUID
    event_type: str
    entity_type: Optional[str] = None
    entity_id: Optional[UUID] = None
    event_data: dict  # Full snapshot at time of event
    ip_address: Optional[str] = None
    created_at: datetime  # Immutable — no UPDATE ever
