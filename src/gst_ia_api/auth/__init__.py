"""JWT authentication and API-key hashing for the GST-IA API.

JWT claims:
  sub  — tenant_id (UUID string)
  plan — 'starter' | 'professional' | 'enterprise'
  iat  — issued-at (auto-set by python-jose)
  exp  — expiry (default 24h)

API keys are stored as SHA-256(key_hex); plaintext is never persisted.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt   # noqa: F401  (re-exported for callers)

_ALGORITHM = 'HS256'
_DEFAULT_EXPIRE_HOURS = 24


def create_access_token(
    tenant_id: str,
    *,
    plan: str = 'starter',
    secret_key: str,
    expires_hours: int = _DEFAULT_EXPIRE_HOURS,
) -> str:
    """Encode a JWT for ``tenant_id``."""
    payload = {
        'sub':  tenant_id,
        'plan': plan,
        'exp':  datetime.now(timezone.utc) + timedelta(hours=expires_hours),
    }
    return jwt.encode(payload, secret_key, algorithm=_ALGORITHM)


def decode_access_token(token: str, *, secret_key: str) -> dict:
    """Decode and verify a JWT. Raises JWTError on any failure."""
    return jwt.decode(token, secret_key, algorithms=[_ALGORITHM])


def get_tenant_id(token: str, *, secret_key: str) -> str:
    """Return the tenant_id from a valid JWT, or raise JWTError."""
    claims = decode_access_token(token, secret_key=secret_key)
    return claims['sub']


def generate_api_key() -> str:
    """Generate a cryptographically secure API key: 32 random bytes, hex-encoded."""
    return secrets.token_hex(32)


def hash_api_key(raw_key: str) -> str:
    """Return SHA-256 hex digest of raw_key. Store only this — never the plaintext."""
    return hashlib.sha256(raw_key.encode('utf-8')).hexdigest()


def verify_api_key(raw_key: str, stored_hash: str) -> bool:
    """Constant-time comparison of a submitted key against its stored hash."""
    return secrets.compare_digest(hash_api_key(raw_key), stored_hash)
