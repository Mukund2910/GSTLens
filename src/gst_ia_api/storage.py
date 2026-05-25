"""S3/MinIO file storage with tenant-isolated paths.

S3 path format (PRD Section 16.2):
  uploads/{tenant_id}/{client_id}/{job_id}/{sha256(filename)[:16]}

Files are never stored with their original name — only a 16-char hash prefix.
This eliminates path traversal risk and avoids filename collisions.
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)


def build_s3_key(
    *,
    tenant_id: str,
    client_id: str,
    job_id: str,
    filename: str,
) -> str:
    """Return the S3 object key for a given file upload.

    Key format: ``uploads/{tenant_id}/{client_id}/{job_id}/{sha256(filename)[:16]}``
    """
    name_hash = hashlib.sha256(filename.encode('utf-8')).hexdigest()[:16]
    return f'uploads/{tenant_id}/{client_id}/{job_id}/{name_hash}'


class S3Storage:
    """Thin wrapper around boto3 S3 client with tenant-isolated paths.

    Args:
        bucket:        S3 bucket name.
        endpoint_url:  Custom endpoint for MinIO (None → AWS).
        s3_client:     Injectable boto3-compatible client for testing.
    """

    def __init__(
        self,
        bucket: str,
        *,
        endpoint_url: Optional[str] = None,
        s3_client: Optional[Any] = None,
    ) -> None:
        self._bucket       = bucket
        self._endpoint_url = endpoint_url
        self._client       = s3_client

    def _boto_client(self) -> Any:
        if self._client is not None:
            return self._client
        import boto3
        kwargs: dict = {}
        if self._endpoint_url:
            kwargs['endpoint_url'] = self._endpoint_url
        return boto3.client('s3', **kwargs)

    def upload(
        self,
        *,
        tenant_id: str,
        client_id: str,
        job_id: str,
        filename: str,
        data: bytes,
    ) -> str:
        """Upload ``data`` and return the S3 key."""
        key    = build_s3_key(tenant_id=tenant_id, client_id=client_id,
                               job_id=job_id, filename=filename)
        client = self._boto_client()
        client.put_object(Bucket=self._bucket, Key=key, Body=data)
        logger.info('storage: uploaded key=%s size=%d', key, len(data))
        return key

    def download(self, key: str) -> bytes:
        """Download and return the object at ``key``."""
        client = self._boto_client()
        resp   = client.get_object(Bucket=self._bucket, Key=key)
        return resp['Body'].read()

    def delete(self, keys: list[str]) -> None:
        """Delete one or more S3 objects."""
        if not keys:
            return
        client  = self._boto_client()
        objects = [{'Key': k} for k in keys]
        client.delete_objects(Bucket=self._bucket, Delete={'Objects': objects})
        logger.info('storage: deleted %d objects', len(keys))

    def presign_url(self, key: str, *, expires_seconds: int = 3600) -> str:
        """Return a pre-signed GET URL valid for ``expires_seconds``."""
        client = self._boto_client()
        return client.generate_presigned_url(
            'get_object',
            Params={'Bucket': self._bucket, 'Key': key},
            ExpiresIn=expires_seconds,
        )
