from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Optional

from pydantic import BaseModel


class WebhookEventType(StrEnum):
    JOB_COMPLETED = 'job.completed'
    JOB_FAILED = 'job.failed'
    HIGH_RISK_DETECTED = 'high_risk_detected'
    NOTICE_DEADLINE = 'notice.deadline'
    VENDOR_RISK_CHANGE = 'vendor.risk_change'


class WebhookEvent(BaseModel):
    event_id: str  # Stable UUID — idempotency key for receiver
    event_type: WebhookEventType
    tenant_id: str
    client_id: Optional[str] = None
    job_id: Optional[str] = None
    payload: dict
    created_at: datetime
    signature: str  # sha256=HMAC-SHA256(payload, tenant_secret)
