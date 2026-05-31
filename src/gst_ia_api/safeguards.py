"""Production startup safeguards.

These checks run at app bootstrap and refuse to start when a known-unsafe
default would silently ship to production. The checks are gated on
``GSTIA_ENV=production`` so dev / test / staging environments are unaffected.

Add a new check here whenever you discover a config knob whose default value
is correct for dev but catastrophic in production. Don't log a warning — raise
``ConfigurationError``. A refused boot beats a silent security incident every
time.
"""
from __future__ import annotations

import base64
import os
from typing import List


class ConfigurationError(RuntimeError):
    """Raised when a production-environment configuration value is unsafe."""


# Values that are explicitly the placeholder defaults from .env.example or
# config.py. If any of these reach production, something has gone wrong in
# the deploy pipeline.
_JWT_SECRET_DEV_DEFAULT  = 'dev_secret_change_in_production'
_S3_BUCKET_DEV_DEFAULT   = 'gst-ia-files'

# Two placeholders are in play: the `.env.example` template value and the
# `GSTIASettings.encryption_key` default. Both must be rejected in production.
_ENCRYPTION_KEY_PLACEHOLDERS = frozenset({
    'dev_encryption_key_change_prod==',     # config.py default
    'change_me_32_bytes_base64_encoded=',   # .env.example placeholder
})

# AES-256-GCM requires 256 bits = 32 bytes of key material after decoding.
_AES_256_KEY_BYTES = 32


def _decoded_key_length(raw: str) -> int:
    """Effective AES key length in bytes.

    First tries a strict base64 decode (the documented input shape); if that
    fails the raw UTF-8 byte length is returned. Returns 0 for empty input.
    """
    if not raw:
        return 0
    try:
        return len(base64.b64decode(raw, validate=True))
    except Exception:
        return len(raw.encode('utf-8'))

# Marker that opts a process into the strict checks.
_PROD_ENV_VALUES = frozenset({'production', 'prod', 'live'})


def is_production(env_value: str | None = None) -> bool:
    """Return True if the current process is running in production.

    `GSTIA_ENV` is the canonical knob; values 'production' / 'prod' / 'live'
    activate the strict-mode checks. Anything else (including unset) leaves
    them off, which is what dev / test / staging want.
    """
    raw = env_value if env_value is not None else os.environ.get('GSTIA_ENV', '')
    return raw.strip().lower() in _PROD_ENV_VALUES


def check_production_safeguards(env: dict[str, str] | None = None) -> None:
    """Raise `ConfigurationError` if any unsafe production default is active.

    Pass an explicit `env` dict to make the check fully testable.
    No-op when `GSTIA_ENV` is not set to a production value.
    """
    env = os.environ if env is None else env
    if not is_production(env.get('GSTIA_ENV')):
        return

    failures: List[str] = []

    # ── JWT_SECRET_KEY ────────────────────────────────────────────────────────
    # FirebaseAuthMiddleware's HS256 fallback uses this. If it equals the dev
    # placeholder, any attacker who knows the public placeholder can mint
    # tokens that pass auth on this deployment.
    jwt_secret = env.get('JWT_SECRET_KEY', '')
    if not jwt_secret or jwt_secret == _JWT_SECRET_DEV_DEFAULT:
        failures.append(
            "JWT_SECRET_KEY is empty or equals the dev placeholder "
            f"'{_JWT_SECRET_DEV_DEFAULT}'. Set a unique, high-entropy "
            "secret before booting production — until then every HS256 "
            "JWT signed with the public placeholder will be accepted."
        )

    # ── GSTIA_S3_BUCKET ───────────────────────────────────────────────────────
    # The default bucket name 'gst-ia-files' is a placeholder. A prod deploy
    # that forgets to override this will accept uploads but every read will
    # fail later (bucket does not exist / does not belong to us).
    s3_bucket = env.get('GSTIA_S3_BUCKET', '')
    if not s3_bucket or s3_bucket == _S3_BUCKET_DEV_DEFAULT:
        failures.append(
            f"GSTIA_S3_BUCKET is empty or equals the placeholder "
            f"'{_S3_BUCKET_DEV_DEFAULT}'. Set this to the bucket name that "
            "actually exists in this environment — otherwise uploads will "
            "look successful but every subsequent read will fail."
        )

    # ── GSTIA_ENCRYPTION_KEY ──────────────────────────────────────────────────
    # AES-256-GCM protects result_json, vendor PII, and tenant GSTIN per the
    # PRD Section 16.6. A prod deploy that ships the placeholder key encrypts
    # everything with a known-public value — equivalent to no encryption.
    enc_key = env.get('GSTIA_ENCRYPTION_KEY', '')
    enc_len = _decoded_key_length(enc_key)
    if not enc_key:
        failures.append(
            'GSTIA_ENCRYPTION_KEY is empty. Set a 32-byte (256-bit) '
            'base64-encoded key — AES-256-GCM cannot run without one.'
        )
    elif enc_key in _ENCRYPTION_KEY_PLACEHOLDERS:
        failures.append(
            f"GSTIA_ENCRYPTION_KEY equals the placeholder '{enc_key}'. "
            'Generate a fresh 32-byte key (eg. '
            '`python -c "import secrets,base64; print(base64.b64encode(secrets.token_bytes(32)).decode())"`) '
            'and set it before booting production.'
        )
    elif enc_len < _AES_256_KEY_BYTES:
        failures.append(
            f'GSTIA_ENCRYPTION_KEY decodes to {enc_len} bytes; '
            f'AES-256-GCM requires {_AES_256_KEY_BYTES} bytes. '
            'A short key is silently zero-padded by the encryption layer, '
            'which weakens the cipher and leaks structure across deploys.'
        )

    # ── GSTIA_DEV_AUTH_BYPASS ─────────────────────────────────────────────────────
    # The dev bypass lets any caller skip Firebase auth by passing X-Dev-Tenant-ID.
    # This is a debugging tool only — it must never reach a production deployment.
    dev_bypass = env.get('GSTIA_DEV_AUTH_BYPASS', '').strip().lower()
    if dev_bypass == 'true':
        failures.append(
            "GSTIA_DEV_AUTH_BYPASS=true — the dev auth bypass is active in production. "
            "Any caller can pass an X-Dev-Tenant-ID header to impersonate any tenant "
            "without a Firebase token. Set GSTIA_DEV_AUTH_BYPASS=false or remove it "
            "before booting production."
        )

    if failures:
        bullets = '\n'.join(f'  - {f}' for f in failures)
        raise ConfigurationError(
            "Refusing to start in production with unsafe configuration:\n"
            + bullets
            + "\n\nFix the deploy environment and try again."
        )
