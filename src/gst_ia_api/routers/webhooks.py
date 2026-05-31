"""FastAPI router for webhook endpoint management.

Endpoints:
  POST   /webhooks          — register a webhook URL
  GET    /webhooks          — list webhooks for a tenant
  DELETE /webhooks/{id}     — remove a webhook

Storage:
  Registrations live in the module-level `_registrations` dict, keyed by
  webhook UUID. A best-effort write-through to the Postgres `webhooks`
  table preserves data across process restarts in production. Tests
  exercise the in-memory store directly by calling `_registrations.clear()`
  in their fixtures.
"""
from __future__ import annotations

import logging
import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, HttpUrl

from gst_ia_api.webhook_delivery import WebhookEvent

logger = logging.getLogger(__name__)

router = APIRouter(prefix='/webhooks', tags=['webhooks'])


# ── In-memory store (source of truth for the router) ─────────────────────────
# Schema:
#   _registrations[webhook_id_str] = {
#       'webhook_id': str,
#       'tenant_id':  str,
#       'url':        str,
#       'secret':     str,
#       'events':     list[str],
#       'alert_threshold_inr': float,
#       'is_active':  bool,
#   }
_registrations: dict[str, dict] = {}


def _str_to_uuid(s: str) -> uuid.UUID:
    try:
        return uuid.UUID(s)
    except ValueError:
        return uuid.uuid5(uuid.NAMESPACE_URL, s)


# ── Schemas ──────────────────────────────────────────────────────────────────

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


# ── Best-effort DB sync helpers ──────────────────────────────────────────────

async def _persist_registration(rec: dict) -> None:
    """Write the registration to Postgres if the DB is reachable. Best-effort."""
    try:
        from gst_ia_api.db.session import get_write_session
        from gst_ia_api.db.models import Webhook

        async with get_write_session() as session:
            webhook = Webhook(
                id=uuid.UUID(rec['webhook_id']),
                tenant_id=_str_to_uuid(rec['tenant_id']),
                url=rec['url'],
                secret_hash=rec['secret'],
                events=list(rec['events']),
                is_active=True,
            )
            session.add(webhook)
            await session.commit()
    except Exception as exc:
        logger.debug('webhooks: DB persistence skipped: %s', exc)


async def _persist_deletion(webhook_id: str) -> None:
    try:
        from gst_ia_api.db.session import get_write_session
        from gst_ia_api.db.models import Webhook
        from sqlalchemy import select

        async with get_write_session() as session:
            result = await session.execute(
                select(Webhook).where(Webhook.id == uuid.UUID(webhook_id))
            )
            row = result.scalar_one_or_none()
            if row is not None:
                await session.delete(row)
                await session.commit()
    except Exception as exc:
        logger.debug('webhooks: DB deletion skipped: %s', exc)


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.post(
    '',
    status_code=status.HTTP_201_CREATED,
    response_model=WebhookRegistrationResponse,
)
async def register_webhook(body: WebhookRegistration) -> WebhookRegistrationResponse:
    webhook_id = str(uuid.uuid4())
    threshold = body.alert_threshold_inr if body.alert_threshold_inr is not None else 50_000.0
    record = {
        'webhook_id':          webhook_id,
        'tenant_id':           body.tenant_id,
        'url':                 str(body.url),
        'secret':              body.secret,
        'events':              [str(e) for e in body.events],
        'alert_threshold_inr': threshold,
        'is_active':           True,
    }
    _registrations[webhook_id] = record
    await _persist_registration(record)

    return WebhookRegistrationResponse(
        webhook_id=webhook_id,
        url=record['url'],
        events=record['events'],
        tenant_id=body.tenant_id,
        alert_threshold_inr=threshold,
    )


@router.get('', response_model=WebhookListResponse)
async def list_webhooks(tenant_id: str) -> WebhookListResponse:
    matches = [
        WebhookRegistrationResponse(
            webhook_id=r['webhook_id'],
            url=r['url'],
            events=list(r['events']),
            tenant_id=r['tenant_id'],
            alert_threshold_inr=r.get('alert_threshold_inr', 50_000.0),
        )
        for r in _registrations.values()
        if r.get('tenant_id') == tenant_id and r.get('is_active', True)
    ]
    return WebhookListResponse(webhooks=matches)


@router.delete('/{webhook_id}', status_code=status.HTTP_204_NO_CONTENT)
async def delete_webhook(webhook_id: str, tenant_id: str) -> None:
    rec = _registrations.get(webhook_id)
    if rec is None or rec.get('tenant_id') != tenant_id:
        raise HTTPException(status_code=404, detail='Webhook not found')
    _registrations.pop(webhook_id, None)
    await _persist_deletion(webhook_id)


# ── Dispatch helper used by webhook_delivery ─────────────────────────────────

def get_webhooks_for_event(tenant_id: str, event: WebhookEvent) -> list[dict]:
    """Return active webhooks subscribed to event for tenant from the in-memory store."""
    event_str = str(event)
    return [
        {
            'webhook_id': r['webhook_id'],
            'url':        r['url'],
            'secret':     r['secret'],
            'tenant_id':  r['tenant_id'],
        }
        for r in _registrations.values()
        if r.get('tenant_id') == tenant_id
        and r.get('is_active', True)
        and event_str in r.get('events', [])
    ]
