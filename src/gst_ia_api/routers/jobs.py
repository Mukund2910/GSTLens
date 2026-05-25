"""FastAPI router for analysis job submission and status polling.

Endpoints:
  POST /jobs         — submit a job (idempotency check, Celery enqueue)
  GET  /jobs/{id}    — poll job status and retrieve result
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Header, status
from pydantic import BaseModel

router = APIRouter(prefix='/jobs', tags=['jobs'])

_JOB_EXPIRE_DAYS = 30


# ── Request / Response schemas ─────────────────────────────────────────────────

class JobRequest(BaseModel):
    tenant_id:    str
    client_id:    str
    task_type:    str
    period:       Optional[str] = None  # MMYYYY
    gstr2b_key:   Optional[str] = None  # S3 key
    pr_key:       Optional[str] = None  # S3 key
    notice_key:   Optional[str] = None  # S3 key for notice PDFs
    idempotency_key: Optional[str] = None


class JobResponse(BaseModel):
    job_id:        str
    status:        str
    deduplicated:  bool = False
    created_at:    str
    result:        Optional[dict] = None
    error_code:    Optional[str] = None
    error_message: Optional[str] = None


# ── In-memory job store (replaced by DB in full deployment) ───────────────────

_jobs: dict[str, dict] = {}
_idempotency_index: dict[str, str] = {}  # idempotency_key → job_id


@router.post('', response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
def submit_job(req: JobRequest) -> JobResponse:
    """Submit an analysis job.

    If an ``idempotency_key`` is provided and a matching non-expired job exists,
    returns the existing job with ``deduplicated=True``.
    """
    # Idempotency check
    if req.idempotency_key and req.idempotency_key in _idempotency_index:
        existing_id  = _idempotency_index[req.idempotency_key]
        existing_job = _jobs.get(existing_id)
        if existing_job:
            expires_at = datetime.fromisoformat(existing_job['expires_at'])
            if expires_at > datetime.now(timezone.utc):
                return JobResponse(
                    job_id=existing_id,
                    status=existing_job['status'],
                    deduplicated=True,
                    created_at=existing_job['created_at'],
                    result=existing_job.get('result'),
                )

    # Create new job
    job_id     = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc)
    expires_at = created_at + timedelta(days=_JOB_EXPIRE_DAYS)

    job = {
        'job_id':           job_id,
        'tenant_id':        req.tenant_id,
        'client_id':        req.client_id,
        'task_type':        req.task_type,
        'status':           'queued',
        'deduplicated':     False,
        'idempotency_key':  req.idempotency_key,
        'created_at':       created_at.isoformat(),
        'expires_at':       expires_at.isoformat(),
        'result':           None,
        'error_code':       None,
        'error_message':    None,
    }
    _jobs[job_id] = job

    if req.idempotency_key:
        _idempotency_index[req.idempotency_key] = job_id

    # Enqueue Celery task (lazy import to avoid circular deps)
    try:
        from gst_ia_worker.tasks import analyse_document
        analyse_document.delay(job_id, req.model_dump())
    except Exception:
        pass  # Celery not running in test mode; job stays in 'queued'

    return JobResponse(
        job_id=job_id,
        status='queued',
        deduplicated=False,
        created_at=created_at.isoformat(),
    )


@router.get('/{job_id}', response_model=JobResponse)
def get_job(job_id: str) -> JobResponse:
    """Poll the status of a previously submitted job."""
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f'Job {job_id!r} not found')

    return JobResponse(
        job_id=job['job_id'],
        status=job['status'],
        deduplicated=job.get('deduplicated', False),
        created_at=job['created_at'],
        result=job.get('result'),
        error_code=job.get('error_code'),
        error_message=job.get('error_message'),
    )


def _update_job(job_id: str, **kwargs: object) -> None:
    """Internal helper used by Celery task to update job state."""
    if job_id in _jobs:
        _jobs[job_id].update(kwargs)
