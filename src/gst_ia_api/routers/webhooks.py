"""FastAPI router for webhook endpoint management.

Endpoints:
  POST   /webhooks          — register a webhook URL
  GET    /webhooks          — list webhooks for a tenant
  DELETE /webhooks/{id}     — remove a webhook
"""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, HttpUrl

from gst_ia_api.webhook_delivery import WebhookEvent

router = APIRouter(prefix='/webhooks', tags=['webhooks'])


def _str_to_uuid(s: str) -> uuid.UUID:
    try:
        return uuid.UUID(s)
    except ValueError:
        return uuid.uuid5(uuid.NAMESPACE_URL, s)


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
async def register_webhook(body: WebhookRegistration) -> WebhookRegistrationResponse:
    from gst_ia_api.db.session import get_write_session
    from gst_ia_api.db.models import Webhook

    webhook_id = uuid.uuid4()
    t_uuid = _str_to_uuid(body.tenant_id)

    async with get_write_session() as session:
        webhook = Webhook(
            id=webhook_id,
            tenant_id=t_uuid,
            url=str(body.url),
            secret_hash=body.secret,  # stored as-is; rename/encrypt in production
            events=[str(e) for e in body.events],
            is_active=True,
        )
        session.add(webhook)
        await session.commit()

    return WebhookRegistrationResponse(
        webhook_id=str(webhook_id),
        url=str(body.url),
        events=[str(e) for e in body.events],
        tenant_id=body.tenant_id,
        alert_threshold_inr=body.alert_threshold_inr or 50_000.0,
    )


@router.get('', response_model=WebhookListResponse)
async def list_webhooks(tenant_id: str) -> WebhookListResponse:
    from gst_ia_api.db.session import get_write_session
    from gst_ia_api.db.models import Webhook
    from sqlalchemy import select

    t_uuid = _str_to_uuid(tenant_id)

    async with get_write_session() as session:
        result = await session.execute(
            select(Webhook).where(Webhook.tenant_id == t_uuid, Webhook.is_active == True)  # noqa: E712
        )
        rows = result.scalars().all()

    return WebhookListResponse(webhooks=[
        WebhookRegistrationResponse(
            webhook_id=str(w.id),
            url=w.url,
            events=list(w.events),
            tenant_id=tenant_id,
            alert_threshold_inr=50_000.0,
        )
        for w in rows
    ])


@router.delete('/{webhook_id}', status_code=status.HTTP_204_NO_CONTENT)
async def delete_webhook(webhook_id: str, tenant_id: str) -> None:
    from gst_ia_api.db.session import get_write_session
    from gst_ia_api.db.models import Webhook
    from sqlalchemy import select

    try:
        w_uuid = uuid.UUID(webhook_id)
    except ValueError:
        raise HTTPException(status_code=404, detail='Webhook not found')

    t_uuid = _str_to_uuid(tenant_id)

    async with get_write_session() as session:
        result = await session.execute(
            select(Webhook).where(Webhook.id == w_uuid, Webhook.tenant_id == t_uuid)
        )
        webhook = result.scalar_one_or_none()
        if webhook is None:
            raise HTTPException(status_code=404, detail='Webhook not found')
        await session.delete(webhook)
        await session.commit()


def get_webhooks_for_event(tenant_id: str, event: WebhookEvent) -> list[dict]:
    """Return active webhooks subscribed to event for tenant. Uses sync DB session."""
    from gst_ia_api.db.session import get_sync_session
    from gst_ia_api.db.models import Webhook
    from sqlalchemy import select

    t_uuid = _str_to_uuid(tenant_id)

    with get_sync_session() as session:
        result = session.execute(
            select(Webhook).where(
                Webhook.tenant_id == t_uuid,
                Webhook.is_active == True,  # noqa: E712
                Webhook.events.contains([str(event)]),
            )
        )
        rows = result.scalars().all()

    return [
        {'webhook_id': str(w.id), 'url': w.url, 'secret': w.secret_hash, 'tenant_id': tenant_id}
        for w in rows
    ]
