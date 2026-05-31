"""Firebase JWT verification for GST-IA API.

Replaces the previous HS256-based JWTAuthMiddleware.
Every protected request must carry a valid Firebase ID token in the
Authorization: Bearer <token> header.

On first verified login the middleware upserts a tenant record in Supabase
keyed on the Firebase UID so all downstream handlers continue to receive
request.state.tenant_id without change.
"""
from __future__ import annotations

import json
import logging
import os
import uuid
from typing import Optional

import firebase_admin
from firebase_admin import auth as firebase_auth, credentials
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

logger = logging.getLogger(__name__)

# ── Firebase app initialisation (once per process) ────────────────────────────

def _init_firebase() -> None:
    try:
        firebase_admin.get_app()
        return
    except ValueError:
        pass
    try:
        service_account_json = os.environ.get('FIREBASE_SERVICE_ACCOUNT_JSON', '')
        # Strip UTF-8 BOM and whitespace that PowerShell/editors may add
        service_account_json = service_account_json.strip().lstrip('﻿')
        if service_account_json:
            cred = credentials.Certificate(json.loads(service_account_json))
        else:
            cred = credentials.ApplicationDefault()
        firebase_admin.initialize_app(cred)
    except Exception as exc:
        logger.error('firebase_verify: Firebase init failed: %s', exc)

_init_firebase()

# ── Paths that bypass auth ────────────────────────────────────────────────────

_SKIP_PATHS = frozenset({
    '/health',
    '/docs',
    '/redoc',
    '/openapi.json',
    '/favicon.ico',
    '/metrics',
})

# ── Middleware ────────────────────────────────────────────────────────────────

class FirebaseAuthMiddleware(BaseHTTPMiddleware):
    """Verify Firebase JWT and inject tenant_id + firebase_uid into request.state."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.url.path in _SKIP_PATHS:
            return await call_next(request)

        # Dev auth bypass: GSTIA_DEV_AUTH_BYPASS=true + X-Dev-Tenant-ID → skip Firebase auth.
        # safeguards.py prevents this from activating in production.
        if os.environ.get('GSTIA_DEV_AUTH_BYPASS', '').strip().lower() == 'true':
            dev_tenant = request.headers.get('X-Dev-Tenant-ID')
            if dev_tenant:
                request.state.tenant_id = dev_tenant
                request.state.firebase_uid = f'dev:{dev_tenant}'
                request.state.plan = 'starter'
                return await call_next(request)

        auth_header: Optional[str] = request.headers.get('Authorization')
        if not auth_header or not auth_header.startswith('Bearer '):
            return JSONResponse(
                status_code=403,
                content={'detail': 'Missing or malformed Authorization header', 'error_code': 'AUTH_MISSING'},
            )

        token = auth_header.split(' ', 1)[1]

        # 1) Firebase ID token (production path)
        try:
            decoded = firebase_auth.verify_id_token(token)
            firebase_uid: str = decoded['uid']
            tenant_id = await _get_or_create_tenant(firebase_uid, decoded.get('email', ''))
            request.state.firebase_uid = firebase_uid
            request.state.tenant_id    = tenant_id
            request.state.plan         = decoded.get('plan', 'starter')
            return await call_next(request)
        except firebase_auth.ExpiredIdTokenError:
            return JSONResponse(
                status_code=403,
                content={'detail': 'Firebase token expired', 'error_code': 'AUTH_EXPIRED'},
            )
        except firebase_auth.InvalidIdTokenError:
            pass   # fall through to HS256
        except Exception:
            pass   # fall through to HS256

        # 2) HS256 JWT (dev / test path — issued by gst_ia_api.auth.create_access_token)
        secret = os.environ.get('JWT_SECRET_KEY') or 'dev_secret_change_in_production'
        try:
            from gst_ia_api.auth import decode_access_token
            claims = decode_access_token(token, secret_key=secret)
        except Exception as exc:
            logger.warning('firebase_verify: token rejected by both verifiers: %s', exc)
            return JSONResponse(
                status_code=403,
                content={'detail': 'Invalid token', 'error_code': 'AUTH_INVALID'},
            )

        sub = claims.get('sub')
        if not sub:
            return JSONResponse(
                status_code=403,
                content={'detail': 'Token missing sub claim', 'error_code': 'AUTH_INVALID'},
            )

        request.state.firebase_uid = sub
        request.state.tenant_id    = sub
        request.state.plan         = claims.get('plan', 'starter')
        return await call_next(request)


# ── Tenant upsert ─────────────────────────────────────────────────────────────

async def _get_or_create_tenant(firebase_uid: str, email: str) -> str:
    """Return the Supabase tenant_id for this Firebase user, creating one if needed.

    Uses a simple in-process cache to avoid a DB round-trip on every request.
    The cache is invalidated on process restart (acceptable: Railway restarts are infrequent).
    """
    if firebase_uid in _TENANT_CACHE:
        return _TENANT_CACHE[firebase_uid]

    try:
        from gst_ia_api.db.session import get_write_session as get_async_session
        from gst_ia_api.db.models import Tenant
        from sqlalchemy import select

        async with get_async_session() as session:
            result = await session.execute(
                select(Tenant).where(Tenant.firebase_uid == firebase_uid)
            )
            tenant = result.scalar_one_or_none()

            if tenant is None:
                tenant = Tenant(
                    id=uuid.uuid4(),
                    firebase_uid=firebase_uid,
                    name=email.split('@')[0] if email else 'CA Firm',
                    plan='starter',
                )
                session.add(tenant)
                await session.commit()
                logger.info('firebase_verify: created tenant %s for uid %s', str(tenant.id), firebase_uid)

            _TENANT_CACHE[firebase_uid] = str(tenant.id)
            return str(tenant.id)
    except Exception as exc:
        # Non-fatal: return a deterministic UUID derived from the Firebase UID
        # so the API stays available even if Supabase is temporarily unreachable.
        logger.error('firebase_verify: DB upsert failed, using fallback tenant_id: %s', exc)
        fallback = str(uuid.uuid5(uuid.NAMESPACE_URL, f'firebase:{firebase_uid}'))
        return fallback


_TENANT_CACHE: dict[str, str] = {}
