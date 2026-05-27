"""Background tasks for asynchronous job processing via FastAPI BackgroundTasks."""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


def _download_to_temp(s3_key: str) -> Path:
    """Download a Firebase Storage object to a local temp file and return its path."""
    from gst_ia_api.storage import get_storage
    storage = get_storage()
    data = storage.download(s3_key)
    ext = '.' + s3_key.rsplit('/', 1)[-1].split('.')[-1] if '.' in s3_key.rsplit('/', 1)[-1] else '.bin'
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
    tmp.write(data)
    tmp.close()
    return Path(tmp.name)


def analyse_document(job_id: str, job_params: dict) -> dict:
    """Run GST analysis for ``job_id`` and update job status on completion."""
    from gst_ia_api.routers.jobs import _update_job

    logger.info('analyse_document: starting job_id=%s task=%s',
                job_id, job_params.get('task_type'))

    _update_job(job_id, status='processing')

    temp_files: list[Path] = []

    try:
        from gst_ia_core.runner import run_analysis
        from gst_ia_core.models.request import AnalysisRequest, TaskType

        gstr2b_path: Optional[Path] = None
        pr_path:     Optional[Path] = None
        notice_path: Optional[Path] = None

        if job_params.get('gstr2b_key'):
            gstr2b_path = _download_to_temp(job_params['gstr2b_key'])
            temp_files.append(gstr2b_path)

        if job_params.get('pr_key'):
            pr_path = _download_to_temp(job_params['pr_key'])
            temp_files.append(pr_path)

        if job_params.get('notice_key'):
            notice_path = _download_to_temp(job_params['notice_key'])
            temp_files.append(notice_path)

        request = AnalysisRequest(
            task=TaskType(job_params['task_type']),
            period=job_params.get('period') or None,
            gstr2b_path=gstr2b_path,
            purchase_register_path=pr_path,
            notice_path=notice_path,
        )
        result = run_analysis(request)
        _update_job(job_id, status='complete', result=result.model_dump(mode='json'))
        logger.info('analyse_document: completed job_id=%s', job_id)
        return {'status': 'complete', 'job_id': job_id}

    except Exception as exc:
        logger.error('analyse_document: failed job_id=%s error=%s', job_id, exc, exc_info=True)
        _update_job(
            job_id,
            status='failed',
            error_code='INTERNAL_ERROR',
            error_message=str(exc),
        )
        return {'status': 'failed', 'job_id': job_id, 'error': str(exc)}
    finally:
        for p in temp_files:
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass
