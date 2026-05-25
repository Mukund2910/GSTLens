"""Celery tasks for asynchronous job processing.

analyse_document is the sole Celery task for Phase 18.
It wraps gst_ia_core.runner.run_analysis() and updates job status.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def analyse_document(job_id: str, job_params: dict) -> dict:
    """Run GST analysis for ``job_id`` and update job status on completion.

    In full deployment this is registered as a Celery task:
      @celery_app.task(name='analyse_document', bind=True,
                       acks_late=True, max_retries=3,
                       time_limit=300, soft_time_limit=240)

    The bare-function form here allows unit-testing without a Celery broker.
    """
    from gst_ia_api.routers.jobs import _update_job

    logger.info('analyse_document: starting job_id=%s task=%s',
                job_id, job_params.get('task_type'))

    _update_job(job_id, status='processing')

    try:
        from gst_ia_core.runner import run_analysis
        from gst_ia_core.models.request import AnalysisRequest

        request = AnalysisRequest(
            tenant_id=job_params['tenant_id'],
            client_id=job_params['client_id'],
            task_type=job_params['task_type'],
            period=job_params.get('period', ''),
            gstr2b_s3_key=job_params.get('gstr2b_key'),
            pr_s3_key=job_params.get('pr_key'),
        )
        result = run_analysis(request)
        _update_job(job_id, status='complete', result=result.model_dump())
        logger.info('analyse_document: completed job_id=%s', job_id)
        return {'status': 'complete', 'job_id': job_id}

    except Exception as exc:
        logger.error('analyse_document: failed job_id=%s error=%s', job_id, exc)
        _update_job(
            job_id,
            status='failed',
            error_code='INTERNAL_ERROR',
            error_message=str(exc),
        )
        return {'status': 'failed', 'job_id': job_id, 'error': str(exc)}
