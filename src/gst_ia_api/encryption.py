"""AES-256-GCM field-level encryption for sensitive database columns.

Encrypted columns per PRD Section 16.6:
  analysis_jobs     — result_json, file_references
  notice_embeddings — drafted_response
  tenants           — gstin, pan, contact_email

Format: base64url( nonce[12] || ciphertext || tag[16] )
The nonce is randomly generated per encryption call (random IV, never reused).
"""
from __future__ import annotations

import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NONCE_BYTES = 12  # 96-bit nonce — standard for AES-GCM


def _derive_key(raw_key: str) -> bytes:
    """Derive a 32-byte AES key from the config string.

    Pads/truncates to exactly 32 bytes (256 bits).
    In production use a proper KDF (PBKDF2/HKDF) or a key from a vault.
    """
    key_bytes = raw_key.encode('utf-8')
    return (key_bytes + b'\x00' * 32)[:32]


def encrypt(plaintext: str, key: str) -> str:
    """Encrypt plaintext string → base64url-encoded ciphertext blob.

    Returns a string safe for storage in TEXT columns.
    """
    aes   = AESGCM(_derive_key(key))
    nonce = os.urandom(_NONCE_BYTES)
    ct    = aes.encrypt(nonce, plaintext.encode('utf-8'), None)
    return base64.urlsafe_b64encode(nonce + ct).decode('ascii')


def decrypt(blob: str, key: str) -> str:
    """Decrypt a blob produced by :func:`encrypt` → original plaintext."""
    raw   = base64.urlsafe_b64decode(blob.encode('ascii'))
    nonce = raw[:_NONCE_BYTES]
    ct    = raw[_NONCE_BYTES:]
    aes   = AESGCM(_derive_key(key))
    return aes.decrypt(nonce, ct, None).decode('utf-8')
