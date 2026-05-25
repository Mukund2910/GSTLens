"""JWT authentication middleware for GST-IA API.

All endpoints except the skip-list require a valid JWT in:
  Authorization: Bearer <token>

On success: sets request.state.tenant_id and request.state.plan.
On failure: returns 403 (not 401 — PRD Section 16 specifies 403 for isolation).

Skip paths (no auth required):
  /health, /docs, /redoc, /openapi.json, /favicon.ico
"""
from __future__ import annotations

import logging

from fastapi.responses import JSONResponse
from jose import JWTError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

logger = logging.getLogger(__name__)

_SKIP_PREFIXES = (
    '/health',
    '/metrics',
    '/docs',
    '/redoc',
    '/openapi.json',
    '/favicon.ico',
)


class JWTAuthMiddleware(BaseHTTPMiddleware):
    """Enforce Bearer JWT on every request outside _SKIP_PREFIXES.

    Args:
        app:        The ASGI app to wrap.
        secret_key: The HS256 signing secret (read from GSTIASettings).
    """

    def __init__(self, app: ASGIApp, *, secret_key: str) -> None:
        super().__init__(app)
        self._secret = secret_key

    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path

        # Allow skip-listed paths without authentication
        if any(path.startswith(prefix) for prefix in _SKIP_PREFIXES):
            return await call_next(request)

        auth_header = request.headers.get('Authorization', '')
        if not auth_header.startswith('Bearer '):
            return JSONResponse(
                {'detail': 'Missing or invalid Authorization header'},
                status_code=403,
            )

        token = auth_header[len('Bearer '):]
        try:
            from gst_ia_api.auth import decode_access_token
            claims = decode_access_token(token, secret_key=self._secret)
            request.state.tenant_id = claims['sub']
            request.state.plan      = claims.get('plan', 'starter')
        except (JWTError, KeyError, Exception) as exc:
            logger.warning('jwt_middleware: rejected token error=%s path=%s', exc, path)
            return JSONResponse(
                {'detail': 'Invalid or expired token'},
                status_code=403,
            )

        return await call_next(request)
