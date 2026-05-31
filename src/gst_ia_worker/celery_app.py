"""gst_ia_worker application stub — Celery removed, tasks run via FastAPI BackgroundTasks.

The beat schedule below describes the cron timing that drives the four periodic
intelligence jobs (Phase 17). When Celery beat is running it picks this dict up
directly; in BackgroundTasks-only mode the dict is consulted by external schedulers
or by unit tests that verify scheduling configuration.

Schedule entries are simple dicts (rather than Celery `crontab` objects) so the
worker package stays importable without a Celery dependency.
"""
from __future__ import annotations


CELERYBEAT_SCHEDULE: dict = {
    # Pre-reconciliation alert: 8 AM on the 12th of every month
    'pre-recon-alert': {
        'task':     'gst_ia_worker.background_jobs.run_pre_reconciliation_alert',
        'schedule': {'day_of_month': 12, 'hour': 8, 'minute': 0},
    },
    # ITC trend report: 9 AM on the 1st of every month
    'itc-trend-report': {
        'task':     'gst_ia_worker.background_jobs.run_itc_trend_report',
        'schedule': {'day_of_month': 1, 'hour': 9, 'minute': 0},
    },
    # Notice deadline check: daily at 8 AM
    'notice-deadlines': {
        'task':     'gst_ia_worker.background_jobs.run_notice_deadline_check',
        'schedule': {'hour': 8, 'minute': 0},
    },
    # Cleanup expired jobs: nightly at 2 AM
    'cleanup-expired': {
        'task':     'gst_ia_worker.background_jobs.run_cleanup_expired_jobs',
        'schedule': {'hour': 2, 'minute': 0},
    },
}
