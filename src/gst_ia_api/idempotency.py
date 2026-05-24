from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Optional, Protocol, runtime_checkable


_TTL_SECONDS = 86_400  # 24 hours


@runtime_checkable
class RedisClient(Protocol):
    def get(self, key: str) -> Optional[bytes]: ...
    def setex(self, key: str, ttl: int, value: str) -> None: ...


def _file_sha256(path: Path) -> str:
    """Return hex SHA-256 of file contents."""
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def generate_idempotency_key(
    tenant_id: str,
    client_id: str,
    period: str,
    gstr2b_path: Optional[Path],
    pr_path: Optional[Path],
) -> str:
    """Return a stable SHA-256 key over the job's identifying inputs.

    Key = SHA-256("{tenant_id}:{client_id}:{period}:{gstr2b_hash}:{pr_hash}")
    File hashes are '' when the path is absent (task may not need both files).
    """
    gstr2b_hash = _file_sha256(gstr2b_path) if gstr2b_path else ''
    pr_hash = _file_sha256(pr_path) if pr_path else ''
    raw = f'{tenant_id}:{client_id}:{period}:{gstr2b_hash}:{pr_hash}'
    return hashlib.sha256(raw.encode()).hexdigest()


class IdempotencyResult:
    __slots__ = ('deduplicated', 'job_id')

    def __init__(self, deduplicated: bool, job_id: str) -> None:
        self.deduplicated = deduplicated
        self.job_id = job_id


def check_idempotency(
    redis: RedisClient,
    idempotency_key: str,
    new_job_id: str,
) -> IdempotencyResult:
    """Check whether a job with this key already exists in the 24h window.

    - If the key exists in Redis: return (deduplicated=True, existing_job_id).
    - If not: store new_job_id under the key (TTL=24h) and return
      (deduplicated=False, new_job_id).
    """
    redis_key = f'idempotency:{idempotency_key}'
    existing = redis.get(redis_key)

    if existing is not None:
        payload = json.loads(existing.decode() if isinstance(existing, bytes) else existing)
        return IdempotencyResult(deduplicated=True, job_id=payload['job_id'])

    redis.setex(redis_key, _TTL_SECONDS, json.dumps({'job_id': new_job_id}))
    return IdempotencyResult(deduplicated=False, job_id=new_job_id)
