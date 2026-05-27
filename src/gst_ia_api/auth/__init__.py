import hashlib
import secrets


def generate_api_key() -> str:
    """Generate a secure random API key (gstia_ prefix + 64 hex chars)."""
    return f"gstia_{secrets.token_hex(32)}"


def hash_api_key(key: str) -> str:
    """Return SHA-256 hex digest of the API key for storage."""
    return hashlib.sha256(key.encode()).hexdigest()
