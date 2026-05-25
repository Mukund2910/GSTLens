"""structlog configuration for GST-IA API.

Call configure_logging() once at application startup (main.py lifespan).
After that, every logger obtained via structlog.get_logger() emits JSON with
correlation_id and tenant_id automatically bound from context vars.

Usage:
    import structlog
    log = structlog.get_logger()
    log.info('job_received', correlation_id='req_x1', tenant_id='t_abc', task='reconcile')
"""
from __future__ import annotations

import logging
import sys

import structlog


def configure_logging(log_level: str = 'INFO') -> None:
    """Configure structlog with JSON rendering and stdlib integration.

    Must be called once before any log statements are emitted.
    Sets both structlog and stdlib root logger to the given level.
    """
    shared_processors: list = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt='iso', utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    structlog.configure(
        processors=shared_processors + [
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        processor=structlog.processors.JSONRenderer(),
        foreign_pre_chain=shared_processors,
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers = [handler]
    root_logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))


def bind_request_context(*, correlation_id: str, tenant_id: str | None = None) -> None:
    """Bind correlation_id and tenant_id to the current async/thread context.

    Call this at the start of each request (e.g., in middleware) so that all
    log lines emitted during that request automatically carry these fields.
    """
    ctx: dict = {'correlation_id': correlation_id}
    if tenant_id:
        ctx['tenant_id'] = tenant_id
    structlog.contextvars.bind_contextvars(**ctx)


def clear_request_context() -> None:
    """Clear context vars at the end of each request."""
    structlog.contextvars.clear_contextvars()
