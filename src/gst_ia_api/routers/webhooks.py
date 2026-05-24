from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, HttpUrl

from gst_ia_api.webhook_delivery import WebhookEvent

router = APIRouter(prefix='/webhooks', tags=['webhooks'])

# In-memory store (replaced by DB in Phase 18)
_registrations: dict[str, dict] = {}


class WebhookRegistration(BaseModel):
    url: HttpUrl
    secret: str
    events: list[WebhookEvent]
    tenant_id: str
    alert_threshold_inr: Optional[float] = 50_000.0


class WebhookRegistrationResponse(BaseModel):
    webhook_id: str
    url: str
    events: list[str]
    tenant_id: str
    alert_threshold_inr: float


class WebhookListResponse(BaseModel):
    webhooks: list[WebhookRegistrationResponse]


@router.post('', status_code=status.HTTP_201_CREATED, response_model=WebhookRegistrationResponse)
def register_webhook(body: WebhookRegistration) -> WebhookRegistrationResponse:
    """Register a new webhook endpoint for one or more event types."""
    webhook_id = str(uuid.uuid4())
    _registrations[webhook_id] = {
        'webhook_id': webhook_id,
        'url': str(body.url),
        'secret': body.secret,
        'events': [str(e) for e in body.events],
        'tenant_id': body.tenant_id,
        'alert_threshold_inr': body.alert_threshold_inr or 50_000.0,
    }
    return WebhookRegistrationResponse(
        webhook_id=webhook_id,
        url=str(body.url),
        events=[str(e) for e in body.events],
        tenant_id=body.tenant_id,
        alert_threshold_inr=body.alert_threshold_inr or 50_000.0,
    )


@router.get('', response_model=WebhookListResponse)
def list_webhooks(tenant_id: str) -> WebhookListResponse:
    """List all registered webhooks for a tenant."""
    webhooks = [
        WebhookRegistrationResponse(**r)
        for r in _registrations.values()
        if r['tenant_id'] == tenant_id
    ]
    return WebhookListResponse(webhooks=webhooks)


@router.delete('/{webhook_id}', status_code=status.HTTP_204_NO_CONTENT)
def delete_webhook(webhook_id: str, tenant_id: str) -> None:
    """Remove a registered webhook."""
    reg = _registrations.get(webhook_id)
    if reg is None or reg['tenant_id'] != tenant_id:
        raise HTTPException(status_code=404, detail='Webhook not found')
    del _registrations[webhook_id]


def get_webhooks_for_event(tenant_id: str, event: WebhookEvent) -> list[dict]:
    """Return all registered webhooks for a tenant that subscribe to event."""
    return [
        r for r in _registrations.values()
        if r['tenant_id'] == tenant_id and str(event) in r['events']
    ]
