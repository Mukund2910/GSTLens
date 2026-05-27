"""Firebase Storage file storage with tenant-isolated paths.

Storage path format (PRD Section 16.2):
  uploads/{tenant_id}/{client_id}/{job_id}/{sha256(filename)[:16]}{ext}

Files are never stored with their original name — only a 16-char hash prefix
plus the original lowercase extension (e.g. .xlsx, .csv, .pdf).
This eliminates path traversal risk and avoids filename collisions while
preserving the extension so workers can detect the file type correctly.

Uses google-cloud-storage (Firebase Storage backend) instead of boto3/S3.
Credentials come from FIREBASE_SERVICE_ACCOUNT_JSON env var (same service
account used by FirebaseAuthMiddleware).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import timedelta
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

_BUCKET_ENV = 'GSTIA_FIREBASE_STORAGE_BUCKET'


def get_storage() -> 'S3Storage':
    """Return a configured S3Storage instance from environment variables."""
    bucket = os.environ.get(_BUCKET_ENV, '')
    if not bucket:
        raise RuntimeError(
            f'Environment variable {_BUCKET_ENV} is not set. '
            'Set it to your Firebase Storage bucket name '
            '(e.g. yourproject.firebasestorage.app).'
        )
    return S3Storage(bucket=bucket)


def build_s3_key(
    *,
    tenant_id: str,
    client_id: str,
    job_id: str,
    filename: str,
) -> str:
    """Return the storage object path for a given file upload.

    Path format: ``uploads/{tenant_id}/{client_id}/{job_id}/{sha256(filename)[:16]}{ext}``

    The original file extension is preserved so workers can detect the format
    without storing the original filename.
    """
    name_hash = hashlib.sha256(filename.encode('utf-8')).hexdigest()[:16]
    suffix = Path(filename).suffix.lower()
    return f'uploads/{tenant_id}/{client_id}/{job_id}/{name_hash}{suffix}'


def _get_gcs_client() -> Any:
    """Return an authenticated google-cloud-storage Client."""
    from google.cloud import storage as gcs
    from google.oauth2 import service_account

    sa_json = os.environ.get('FIREBASE_SERVICE_ACCOUNT_JSON', '').strip().lstrip('﻿')
    if sa_json:
        info = json.loads(sa_json)
        creds = service_account.Credentials.from_service_account_info(
            info,
            scopes=['https://www.googleapis.com/auth/cloud-platform'],
        )
        return gcs.Client(project=info.get('project_id'), credentials=creds)
    # Falls back to Application Default Credentials (GCP-hosted environments)
    return gcs.Client()


class S3Storage:
    """Firebase Storage client with the same interface as the old S3Storage.

    Args:
        bucket:    Firebase Storage bucket name (e.g. 'gstlens.firebasestorage.app').
        gcs_client: Injectable GCS client for testing.
    """

    def __init__(
        self,
        bucket: str,
        *,
        endpoint_url: Optional[str] = None,  # kept for interface compatibility, unused
        gcs_client: Optional[Any] = None,
    ) -> None:
        self._bucket_name = bucket
        self._gcs_client  = gcs_client

    def _bucket(self) -> Any:
        client = self._gcs_client or _get_gcs_client()
        return client.bucket(self._bucket_name)

    def upload(
        self,
        *,
        tenant_id: str,
        client_id: str,
        job_id: str,
        filename: str,
        data: bytes,
    ) -> str:
        """Upload ``data`` and return the storage path key."""
        key  = build_s3_key(tenant_id=tenant_id, client_id=client_id,
                             job_id=job_id, filename=filename)
        blob = self._bucket().blob(key)
        blob.upload_from_string(data)
        logger.info('storage: uploaded key=%s size=%d', key, len(data))
        return key

    def download(self, key: str) -> bytes:
        """Download and return the object at ``key``."""
        blob = self._bucket().blob(key)
        return blob.download_as_bytes()

    def delete(self, keys: list[str]) -> None:
        """Delete one or more storage objects."""
        if not keys:
            return
        bucket = self._bucket()
        bucket.delete_blobs([bucket.blob(k) for k in keys])
        logger.info('storage: deleted %d objects', len(keys))

    def presign_url(self, key: str, *, expires_seconds: int = 3600) -> str:
        """Return a signed GET URL valid for ``expires_seconds``."""
        blob = self._bucket().blob(key)
        return blob.generate_signed_url(
            expiration=timedelta(seconds=expires_seconds),
            method='GET',
            version='v4',
        )
