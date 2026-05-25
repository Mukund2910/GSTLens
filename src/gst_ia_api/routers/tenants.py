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

# In-memory store (replaced by DB in full deployment)
_tenants: dict[str, dict] = {}
_api_keys: dict[str, dict] = {}   # key_hash → {tenant_id, label}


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
def create_tenant(req: TenantCreateRequest) -> TenantResponse:
    """Create a new CA firm tenant."""
    tenant_id = str(uuid.uuid4())
    tenant = {
        'tenant_id': tenant_id,
        'name':      req.name,
        'plan':      req.plan,
        'is_active': True,
    }
    _tenants[tenant_id] = tenant
    return TenantResponse(**tenant)


@router.get('/{tenant_id}', response_model=TenantResponse)
def get_tenant(tenant_id: str) -> TenantResponse:
    """Get tenant details by ID."""
    tenant = _tenants.get(tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail=f'Tenant {tenant_id!r} not found')
    return TenantResponse(**tenant)


@router.post('/{tenant_id}/keys', response_model=APIKeyResponse, status_code=status.HTTP_201_CREATED)
def create_api_key(tenant_id: str, label: Optional[str] = None) -> APIKeyResponse:
    """Generate and return a new API key for a tenant.

    The raw key is returned ONCE. Only its SHA-256 hash is stored.
    """
    if tenant_id not in _tenants:
        raise HTTPException(status_code=404, detail=f'Tenant {tenant_id!r} not found')

    from gst_ia_api.auth import generate_api_key, hash_api_key
    raw_key  = generate_api_key()
    key_hash = hash_api_key(raw_key)
    key_id   = str(uuid.uuid4())

    _api_keys[key_hash] = {'tenant_id': tenant_id, 'label': label, 'key_id': key_id}

    return APIKeyResponse(key=raw_key, key_id=key_id, tenant_id=tenant_id, label=label)
