"""FastAPI router for tenant management.

Endpoints:
  POST /tenants          — create a new tenant
  GET  /tenants/{id}     — get tenant info
  POST /tenants/{id}/keys — generate a new API key for a tenant
"""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

router = APIRouter(prefix='/tenants', tags=['tenants'])


class TenantCreateRequest(BaseModel):
    name:  str
    plan:  str = 'starter'   # starter | professional | enterprise
    gstin: Optional[str] = None
    pan:   Optional[str] = None
    email: Optional[str] = None


class TenantResponse(BaseModel):
    tenant_id: str
    name:      str
    plan:      str
    is_active: bool


class APIKeyResponse(BaseModel):
    key:       str   # Raw key — shown ONCE only, then only hash is stored
    key_id:    str
    tenant_id: str
    label:     Optional[str] = None


@router.post('', response_model=TenantResponse, status_code=status.HTTP_201_CREATED)
async def create_tenant(req: TenantCreateRequest) -> TenantResponse:
    from gst_ia_api.db.session import get_write_session
    from gst_ia_api.db.models import Tenant

    tenant_id = uuid.uuid4()
    async with get_write_session() as session:
        tenant = Tenant(
            id=tenant_id,
            name=req.name,
            plan=req.plan,
            is_active=True,
        )
        session.add(tenant)
        await session.commit()

    return TenantResponse(tenant_id=str(tenant_id), name=req.name, plan=req.plan, is_active=True)


@router.get('/{tenant_id}', response_model=TenantResponse)
async def get_tenant(tenant_id: str) -> TenantResponse:
    from gst_ia_api.db.session import get_write_session
    from gst_ia_api.db.models import Tenant
    from sqlalchemy import select

    try:
        t_uuid = uuid.UUID(tenant_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f'Tenant {tenant_id!r} not found')

    async with get_write_session() as session:
        result = await session.execute(select(Tenant).where(Tenant.id == t_uuid))
        tenant = result.scalar_one_or_none()

    if not tenant:
        raise HTTPException(status_code=404, detail=f'Tenant {tenant_id!r} not found')

    return TenantResponse(
        tenant_id=str(tenant.id),
        name=tenant.name,
        plan=tenant.plan,
        is_active=bool(tenant.is_active),
    )


@router.post('/{tenant_id}/keys', response_model=APIKeyResponse, status_code=status.HTTP_201_CREATED)
async def create_api_key(tenant_id: str, label: Optional[str] = None) -> APIKeyResponse:
    from gst_ia_api.db.session import get_write_session
    from gst_ia_api.db.models import Tenant, APIKey
    from gst_ia_api.auth import generate_api_key, hash_api_key
    from sqlalchemy import select

    try:
        t_uuid = uuid.UUID(tenant_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f'Tenant {tenant_id!r} not found')

    async with get_write_session() as session:
        result = await session.execute(select(Tenant).where(Tenant.id == t_uuid))
        if result.scalar_one_or_none() is None:
            raise HTTPException(status_code=404, detail=f'Tenant {tenant_id!r} not found')

        raw_key = generate_api_key()
        key_id = uuid.uuid4()
        api_key = APIKey(
            id=key_id,
            tenant_id=t_uuid,
            key_hash=hash_api_key(raw_key),
            label=label,
        )
        session.add(api_key)
        await session.commit()

    return APIKeyResponse(key=raw_key, key_id=str(key_id), tenant_id=tenant_id, label=label)
