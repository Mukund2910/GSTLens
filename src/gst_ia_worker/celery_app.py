"""Celery application instance and Beat schedule for gst_ia_worker."""
from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

app = Celery('gst_ia_worker')

app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    timezone='Asia/Kolkata',
    beat_schedule={
        'pre-recon-alert': {
            'task': 'gst_ia_worker.background_jobs.pre_reconciliation_alert',
            'schedule': crontab(day_of_month='12', hour='8', minute='0'),
        },
        'itc-trend-report': {
            'task': 'gst_ia_worker.background_jobs.itc_trend_report',
            'schedule': crontab(day_of_month='1', hour='9', minute='0'),
        },
        'notice-deadlines': {
            'task': 'gst_ia_worker.background_jobs.notice_deadline_check',
            'schedule': crontab(hour='8', minute='0'),
        },
        'cleanup-expired': {
            'task': 'gst_ia_worker.background_jobs.cleanup_expired_jobs',
            'schedule': crontab(hour='2', minute='0'),
        },
    },
)

CELERYBEAT_SCHEDULE = app.conf.beat_schedule
