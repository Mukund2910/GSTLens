"""FastAPI router for analysis job submission and status polling.

Endpoints:
  POST /jobs         — submit a job (idempotency check, Celery enqueue)
  GET  /jobs/{id}    — poll job status and retrieve result

Tenant isolation: GET /jobs/{id} returns 403 if the JWT tenant_id does not match
the job's owning tenant_id. This enforces isolation at the API layer independent
of the DB RLS layer.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel

from gst_ia_api.metrics import jobs_total, queue_depth

router = APIRouter(prefix='/jobs', tags=['jobs'])

_JOB_EXPIRE_DAYS = 30


# ── Request / Response schemas ─────────────────────────────────────────────────

class JobRequest(BaseModel):
    tenant_id:       str
    client_id:       str
    task_type:       str
    period:          Optional[str] = None  # MMYYYY
    gstr2b_key:      Optional[str] = None  # S3 key
    pr_key:          Optional[str] = None  # S3 key
    notice_key:      Optional[str] = None  # S3 key for notice PDFs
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


def _jwt_tenant(request: Request) -> Optional[str]:
    """Extract tenant_id from JWT middleware state (None if not set)."""
    return getattr(request.state, 'tenant_id', None)


@router.post('', response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
def submit_job(req: JobRequest, request: Request) -> JobResponse:
    """Submit an analysis job.

    The owning tenant is the tenant_id from the JWT (if middleware is active)
    or the body tenant_id (dev/test mode without middleware).

    If an ``idempotency_key`` is provided and a matching non-expired job exists
    for the same tenant, returns the existing job with ``deduplicated=True``.
    """
    # JWT tenant overrides body tenant when middleware is active
    owner_tenant = _jwt_tenant(request) or req.tenant_id

    # Idempotency check (scoped to owner_tenant)
    if req.idempotency_key and req.idempotency_key in _idempotency_index:
        existing_id  = _idempotency_index[req.idempotency_key]
        existing_job = _jobs.get(existing_id)
        if existing_job and existing_job['tenant_id'] == owner_tenant:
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
        'job_id':          job_id,
        'tenant_id':       owner_tenant,
        'client_id':       req.client_id,
        'task_type':       req.task_type,
        'status':          'queued',
        'deduplicated':    False,
        'idempotency_key': req.idempotency_key,
        'created_at':      created_at.isoformat(),
        'expires_at':      expires_at.isoformat(),
        'result':          None,
        'error_code':      None,
        'error_message':   None,
    }
    _jobs[job_id] = job

    if req.idempotency_key:
        _idempotency_index[req.idempotency_key] = job_id

    tenant_plan = getattr(request.state, 'plan', 'starter')
    jobs_total.labels(task=req.task_type, status='queued', tenant_plan=tenant_plan).inc()
    queue_depth.set(len([j for j in _jobs.values() if j['status'] == 'queued']))

    try:
        from gst_ia_worker.tasks import analyse_document
        analyse_document.delay(job_id, req.model_dump())
    except Exception:
        pass  # Celery not running in test/dev mode

    return JobResponse(
        job_id=job_id,
        status='queued',
        deduplicated=False,
        created_at=created_at.isoformat(),
    )


@router.get('/{job_id}', response_model=JobResponse)
def get_job(job_id: str, request: Request) -> JobResponse:
    """Poll the status of a previously submitted job.

    Returns 403 if the requesting tenant (from JWT) does not own the job.
    Returns 404 if the job does not exist.
    """
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f'Job {job_id!r} not found')

    requesting_tenant = _jwt_tenant(request)
    if requesting_tenant and job['tenant_id'] != requesting_tenant:
        raise HTTPException(
            status_code=403,
            detail='Access denied — job belongs to a different tenant',
        )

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
        new_status = str(kwargs.get('status', ''))
        if new_status in ('complete', 'failed'):
            job = _jobs[job_id]
            jobs_total.labels(
                task=job.get('task_type', 'unknown'),
                status=new_status,
                tenant_plan='unknown',
            ).inc()
            queue_depth.set(len([j for j in _jobs.values() if j['status'] == 'queued']))
