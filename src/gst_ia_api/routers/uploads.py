"""FastAPI router for secure file uploads.

Endpoint:
  POST /uploads   — upload a file (GSTR-2B JSON, Purchase Register XLSX, Notice PDF)

All 5 upload security checks run via run_upload_checks() before the file is accepted.
"""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, UploadFile, status
from pydantic import BaseModel

from gst_ia_core.validation.upload_security import run_upload_checks

logger = logging.getLogger(__name__)

router = APIRouter(prefix='/uploads', tags=['uploads'])


class UploadResponse(BaseModel):
    filename: str
    size:     int
    s3_key:   Optional[str] = None
    message:  str


@router.post('', response_model=UploadResponse, status_code=status.HTTP_200_OK)
async def upload_file(
    file: UploadFile,
    tenant_id: str,
    client_id: str,
    job_id: str,
) -> UploadResponse:
    """Accept and validate an uploaded file, then store it to S3.

    Returns the S3 key on success. Returns 422 with error detail on security failure.
    """
    data = await file.read()
    filename = file.filename or 'unknown'

    # Write to temp file so upload_security checks can use Path API
    with tempfile.NamedTemporaryFile(suffix=Path(filename).suffix, delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)

    try:
        failure = run_upload_checks(tmp_path)
    finally:
        try:
            tmp_path.unlink()
        except OSError:
            pass

    if failure is not None:
        reason, detail = failure
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(reason),
        )

    # Upload to Firebase Storage
    try:
        from gst_ia_api.storage import get_storage
        storage = get_storage()
        s3_key = storage.upload(
            tenant_id=tenant_id,
            client_id=client_id,
            job_id=job_id,
            filename=filename,
            data=data,
        )
        logger.info('uploads: stored file=%s size=%d key=%s', filename, len(data), s3_key)
    except Exception as exc:
        logger.error('uploads: storage failed file=%s error=%s', filename, exc)
        raise HTTPException(status_code=500, detail=f'File storage failed: {exc}')

    return UploadResponse(
        filename=filename,
        size=len(data),
        s3_key=s3_key,
        message='File accepted',
    )
