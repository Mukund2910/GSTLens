"""FastAPI router for analysis job submission and status polling.

Endpoints:
  POST /jobs         — submit a job (idempotency check, BackgroundTask enqueue)
  GET  /jobs/{id}    — poll job status and retrieve result

Tenant isolation: GET /jobs/{id} returns 403 if the JWT tenant_id does not match
the job's owning tenant_id.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from pydantic import BaseModel

from gst_ia_api.metrics import jobs_total, queue_depth

router = APIRouter(prefix='/jobs', tags=['jobs'])

_JOB_EXPIRE_DAYS = 30


# ── Request / Response schemas ─────────────────────────────────────────────────

class JobRequest(BaseModel):
    tenant_id:       Optional[str] = None  # overridden by JWT when middleware is active
    client_id:       str
    task_type:       str
    period:          Optional[str] = None  # MMYYYY
    gstr2b_key:      Optional[str] = None
    pr_key:          Optional[str] = None
    notice_key:      Optional[str] = None
    idempotency_key: Optional[str] = None


class JobResponse(BaseModel):
    job_id:        str
    status:        str
    task_type:     str = ''
    client_id:     str = ''
    period:        Optional[str] = None
    deduplicated:  bool = False
    created_at:    str
    result:        Optional[dict] = None
    error_code:    Optional[str] = None
    error_message: Optional[str] = None


# ── Helpers ───────────────────────────────────────────────────────────────────

def _jwt_tenant(request: Request) -> Optional[str]:
    return getattr(request.state, 'tenant_id', None)


def _to_uuid(s: str) -> uuid.UUID:
    """Convert any string to a UUID — pass-through for valid UUIDs, uuid5 otherwise."""
    try:
        return uuid.UUID(s)
    except ValueError:
        return uuid.uuid5(uuid.NAMESPACE_URL, s)


def _normalize_match_result(m: dict) -> dict:
    """Flatten a Python MatchResult dict to the flat structure the frontend table expects."""
    pr_ref = m.get('pr_ref') or {}
    gstr2b_ref = m.get('gstr2b_ref') or {}
    invoice_number = pr_ref.get('invoice_number') or gstr2b_ref.get('invoice_number') or ''
    vendor_gstin   = pr_ref.get('vendor_gstin')   or gstr2b_ref.get('vendor_gstin')   or ''
    invoice_date   = str(pr_ref.get('invoice_date') or gstr2b_ref.get('invoice_date') or '')
    total_value    = str(pr_ref.get('total_value') or gstr2b_ref.get('total_value') or '0')
    # vendor_name: prefer MatchResult.vendor_name, then gstr2b_ref (has trade name from GSTN), then pr_ref
    vendor_name = (
        m.get('vendor_name')
        or gstr2b_ref.get('vendor_name')
        or pr_ref.get('vendor_name')
        or ''
    )
    # itc_impact: for MATCHED/FUZZY_MATCH show confirmed ITC; for PROBABLE_MATCH show pending; else at_risk
    status = m.get('match_status', '')
    if status in ('MATCHED', 'FUZZY_MATCH'):
        itc_impact = str(m.get('itc_confirmed', '0'))
    elif status == 'PROBABLE_MATCH':
        itc_impact = str(m.get('itc_pending_confirmation', '0'))
    else:
        itc_impact = str(m.get('itc_at_risk', '0'))
    return {
        'match_status':        status,
        'invoice_number':      invoice_number,
        'vendor_name':         vendor_name,
        'vendor_gstin':        vendor_gstin,
        'invoice_date':        invoice_date,
        'taxable_value':       '0',
        'total_tax':           '0',
        'total_value':         total_value,
        'itc_impact':          itc_impact,
        'mismatch_details':    [],
        'mismatch_explanation': None,
        'vendor_risk_tier':    None,
        'vendor_filing_history': [],
    }


def _normalize_result_for_api(raw: dict) -> dict:
    """Flatten the outer AnalysisResult wrapper into the flat structure the frontend expects.

    The pipeline stores the full AnalysisResult wrapper.  The frontend was designed to receive
    the inner task_result merged with top-level metadata (summary, action_items, confidence).
    This function bridges the gap so old and new DB rows are both handled correctly.
    """
    if 'task_result' not in raw:
        # Already in flat format or unknown structure — return as-is
        return raw

    task_result = raw.get('task_result') or {}
    cb = raw.get('confidence_breakdown') or {}

    def _f(v) -> float:  # safe Decimal-string-or-float → float
        try:
            return float(str(v)) if v is not None else 0.0
        except (ValueError, TypeError):
            return 0.0

    confidence = {
        'level': str(raw.get('confidence_level', 'low') or 'low').lower(),
        'score': int(cb.get('score', 0) or 0),
        'breakdown': {
            'match_rate_pct':     _f(cb.get('match_rate_pct', 0)),
            'probable_match_pct': _f(cb.get('probable_match_pct', 0)),
            'layer1_passed':      bool(cb.get('layer1_passed', False)),
            'layer2_score':       round(_f(cb.get('layer2_score', 0)) * 100),  # 0–1 → 0–100
            'layer3_passed':      bool(cb.get('layer3_passed', False)),
            'data_presence_issues': cb.get('data_presence_issues') or [],
            # reviewer_notes lives on the top-level AnalysisResult, not the
            # confidence breakdown — read it from there (fall back for old rows).
            'reviewer_notes':     raw.get('reviewer_notes') or cb.get('reviewer_notes'),
            'layer1_issues':      raw.get('layer1_issues') or [],
            'layer2_issues':      raw.get('layer2_issues') or [],
            'requires_ca_review': bool(cb.get('requires_ca_review', False)),
        },
    }

    output: dict = {
        **task_result,
        'task_type':         task_result.get('task_type') or raw.get('task', ''),
        'summary':           raw.get('summary', ''),
        'action_items':      raw.get('action_items') or [],
        'requires_ca_review': bool(raw.get('requires_ca_review', False)),
        'confidence':        confidence,
    }

    task_type = output.get('task_type', '')

    if task_type == 'GSTR2B_RECONCILE':
        output['total_invoices'] = task_result.get('total_pr_invoices', 0)
        output['vendor_risk_scores'] = [
            {
                'vendor_name':     v.get('vendor_name') or '',
                'vendor_gstin':    v.get('vendor_gstin', ''),
                'risk_tier':       v.get('risk_tier', 'LOW'),
                'match_rate_pct':  _f(v.get('match_rate_pct', 0)),
                'months_analysed': int(v.get('invoice_count', 0) or 0),
                'itc_at_risk_inr': str(v.get('itc_at_risk_inr', '0')),
                'filing_history':  [],
            }
            for v in (task_result.get('vendor_summary') or [])
        ]
        output['match_results'] = [
            _normalize_match_result(m)
            for m in (task_result.get('match_results') or [])
        ]
        output['itc_block_explanations'] = task_result.get('itc_block_summary') or []

    return output


def _job_to_response(job: object, include_result: bool = True) -> JobResponse:
    from gst_ia_api.db.models import AnalysisJob
    j: AnalysisJob = job  # type: ignore[assignment]
    raw = json.loads(j.result_json_enc) if (include_result and j.result_json_enc) else None
    result = _normalize_result_for_api(raw) if raw else None
    return JobResponse(
        job_id=str(j.id),
        status=j.status,
        task_type=j.task_type or '',
        client_id=str(j.client_id) if j.client_id else '',
        deduplicated=bool(j.deduplicated),
        created_at=j.created_at.isoformat() if j.created_at else '',
        result=result,
        error_code=j.error_code,
        error_message=j.error_message,
    )


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post('', response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
async def submit_job(req: JobRequest, request: Request, background_tasks: BackgroundTasks) -> JobResponse:
    from gst_ia_api.db.session import get_write_session
    from gst_ia_api.db.models import AnalysisJob
    from sqlalchemy import select

    owner_tenant = _jwt_tenant(request) or req.tenant_id or 'anonymous'
    tenant_uuid = _to_uuid(owner_tenant)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=_JOB_EXPIRE_DAYS)

    # Idempotency check
    if req.idempotency_key:
        async with get_write_session() as session:
            result = await session.execute(
                select(AnalysisJob).where(
                    AnalysisJob.idempotency_key == req.idempotency_key,
                    AnalysisJob.tenant_id == tenant_uuid,
                    AnalysisJob.expires_at > now,
                )
            )
            existing = result.scalar_one_or_none()
            if existing:
                return JobResponse(
                    job_id=str(existing.id),
                    status=existing.status,
                    deduplicated=True,
                    created_at=existing.created_at.isoformat() if existing.created_at else '',
                    result=json.loads(existing.result_json_enc) if existing.result_json_enc else None,
                )

    job_id = str(uuid.uuid4())
    async with get_write_session() as session:
        job = AnalysisJob(
            id=uuid.UUID(job_id),
            tenant_id=tenant_uuid,
            client_id=_to_uuid(req.client_id),
            task_type=req.task_type,
            status='queued',
            idempotency_key=req.idempotency_key,
            expires_at=expires_at,
        )
        session.add(job)
        await session.commit()

    tenant_plan = getattr(request.state, 'plan', 'starter')
    jobs_total.labels(task=req.task_type, status='queued', tenant_plan=tenant_plan).inc()
    queue_depth.set(0)  # approximate; full count would require a DB query

    from gst_ia_worker.tasks import analyse_document
    background_tasks.add_task(analyse_document, job_id, req.model_dump())

    return JobResponse(
        job_id=job_id,
        status='queued',
        deduplicated=False,
        created_at=now.isoformat(),
    )


@router.get('', response_model=list[JobResponse])
async def list_jobs(
    request: Request,
    task_type: Optional[str] = None,
    status_filter: Optional[str] = None,
) -> list[JobResponse]:
    from gst_ia_api.db.session import get_write_session
    from gst_ia_api.db.models import AnalysisJob
    from sqlalchemy import select

    tenant_str = _jwt_tenant(request)
    if not tenant_str:
        return []

    tenant_uuid = _to_uuid(tenant_str)

    async with get_write_session() as session:
        q = select(AnalysisJob).where(AnalysisJob.tenant_id == tenant_uuid)
        if task_type:
            q = q.where(AnalysisJob.task_type == task_type)
        if status_filter:
            q = q.where(AnalysisJob.status == status_filter)
        q = q.order_by(AnalysisJob.created_at.desc()).limit(200)
        result = await session.execute(q)
        jobs = result.scalars().all()

    return [_job_to_response(j, include_result=False) for j in jobs]


@router.get('/{job_id}/result')
async def get_job_result(job_id: str, request: Request) -> dict:
    """Return ONLY the analysis result for a completed job (PRD Diagram 7).

    This is a thin alias of GET /jobs/{job_id} for clients that only want the
    payload — useful when polling a long job and the metadata is already known.
    Returns 404 if the job does not exist, 403 if it belongs to a different
    tenant, and 409 with `{status: ...}` if the job has not yet completed.
    """
    full = await get_job(job_id, request)
    if full.status not in ('complete', 'failed'):
        raise HTTPException(
            status_code=409,
            detail={'status': full.status, 'message': 'Job is not yet complete'},
        )
    return {
        'job_id':        full.job_id,
        'status':        full.status,
        'result':        full.result,
        'error_code':    full.error_code,
        'error_message': full.error_message,
    }


@router.get('/{job_id}', response_model=JobResponse)
async def get_job(job_id: str, request: Request) -> JobResponse:
    from gst_ia_api.db.session import get_write_session
    from gst_ia_api.db.models import AnalysisJob
    from sqlalchemy import select

    try:
        job_uuid = uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f'Job {job_id!r} not found')

    async with get_write_session() as session:
        result = await session.execute(select(AnalysisJob).where(AnalysisJob.id == job_uuid))
        job = result.scalar_one_or_none()

    if not job:
        raise HTTPException(status_code=404, detail=f'Job {job_id!r} not found')

    requesting_tenant = _jwt_tenant(request)
    if requesting_tenant and str(job.tenant_id) != requesting_tenant:
        raise HTTPException(status_code=403, detail='Access denied — job belongs to a different tenant')

    return _job_to_response(job)


@router.delete('/{job_id}', status_code=status.HTTP_204_NO_CONTENT)
async def delete_job(job_id: str, request: Request) -> None:
    from gst_ia_api.db.session import get_write_session
    from gst_ia_api.db.models import AnalysisJob
    from sqlalchemy import select

    try:
        job_uuid = uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f'Job {job_id!r} not found')

    async with get_write_session() as session:
        result = await session.execute(select(AnalysisJob).where(AnalysisJob.id == job_uuid))
        job = result.scalar_one_or_none()

        if not job:
            return  # already gone — idempotent

        requesting_tenant = _jwt_tenant(request)
        if requesting_tenant and str(job.tenant_id) != requesting_tenant:
            raise HTTPException(status_code=403, detail='Access denied')

        await session.delete(job)
        await session.commit()


# ── Internal update (called from BackgroundTask thread) ───────────────────────

def _update_job(job_id: str, **kwargs: object) -> None:
    """Update job state in DB — safe to call from a sync background thread."""
    from gst_ia_api.db.session import get_sync_session
    from gst_ia_api.db.models import AnalysisJob

    try:
        job_uuid = uuid.UUID(job_id)
    except ValueError:
        return

    tenant_id_str: Optional[str] = None
    task_type_str: str = 'unknown'

    with get_sync_session() as session:
        job: AnalysisJob | None = session.get(AnalysisJob, job_uuid)
        if job is None:
            return

        new_status = kwargs.get('status')
        if new_status is not None:
            job.status = str(new_status)

        result_data = kwargs.get('result')
        if result_data is not None:
            job.result_json_enc = json.dumps(result_data)

        error_code = kwargs.get('error_code')
        if error_code is not None:
            job.error_code = str(error_code)

        error_message = kwargs.get('error_message')
        if error_message is not None:
            job.error_message = str(error_message)

        # Snapshot identifiers for post-commit work (after the session closes
        # the ORM attributes would be detached).
        tenant_id_str = str(job.tenant_id) if job.tenant_id else None
        task_type_str = job.task_type or 'unknown'

    if new_status in ('complete', 'failed'):
        jobs_total.labels(
            task=task_type_str,
            status=str(new_status),
            tenant_plan='unknown',
        ).inc()
        _fire_job_status_webhooks(
            job_id=job_id,
            tenant_id=tenant_id_str,
            task_type=task_type_str,
            status=str(new_status),
            result=kwargs.get('result'),
            error_code=kwargs.get('error_code'),
            error_message=kwargs.get('error_message'),
        )


def _fire_job_status_webhooks(
    *,
    job_id: str,
    tenant_id: Optional[str],
    task_type: str,
    status: str,
    result: Optional[object] = None,
    error_code: Optional[object] = None,
    error_message: Optional[object] = None,
) -> None:
    """Fire JOB_COMPLETED / JOB_FAILED webhooks to the tenant with PRD-mandated
    retries (30s / 120s / 300s) executed in a background daemon thread so the
    caller is never blocked by webhook latency.

    The job is already persisted before this runs; webhook delivery is
    fire-and-forget from the API path's perspective, but the retry chain
    inside `deliver_webhook_with_retry` is preserved.
    """
    if not tenant_id:
        return
    from gst_ia_api.webhook_delivery import WebhookEvent, dispatch_webhook_async
    from gst_ia_api.routers.webhooks import get_webhooks_for_event

    event = WebhookEvent.JOB_COMPLETED if status == 'complete' else WebhookEvent.JOB_FAILED
    data = {
        'job_id':        job_id,
        'tenant_id':     tenant_id,
        'task_type':     task_type,
        'status':        status,
        'result':        result,
        'error_code':    error_code,
        'error_message': error_message,
    }
    try:
        hooks = get_webhooks_for_event(tenant_id, event)
    except Exception:
        return

    for hook in hooks:
        dispatch_webhook_async(
            webhook_id=hook['webhook_id'],
            url=hook['url'],
            secret=hook['secret'],
            event=event,
            data=data,
            tenant_id=tenant_id,
            job_id=job_id,
        )
