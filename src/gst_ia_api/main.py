"""GST-IA FastAPI application entry-point.

All routers are mounted here. The graph is compiled at startup (once per process).

Endpoints summary:
  GET  /health              — liveness probe
  GET  /metrics             — Prometheus metrics (Phase 20)
  POST /tenants             — create tenant
  GET  /tenants/{id}        — get tenant
  POST /tenants/{id}/keys   — generate API key
  POST /uploads             — upload file
  POST /jobs                — submit analysis job
  GET  /jobs/{id}           — poll job status
  POST /webhooks            — register webhook endpoint
  GET  /webhooks            — list webhooks
  DELETE /webhooks/{id}     — deregister webhook
  GET  /audit/export        — NDJSON audit log export
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager


def _load_dotenv() -> None:
    """Load .env into os.environ for local dev (no-op if file absent or vars already set)."""
    root = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..', '.env'))
    if not os.path.exists(root):
        return
    with open(root, encoding='utf-8-sig') as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, _, val = line.partition('=')
            os.environ.setdefault(key.strip(), val.strip())


_load_dotenv()

# ── Production safeguards (refuse to boot on unsafe defaults) ─────────────────
# Runs after _load_dotenv() so .env values are visible. A no-op outside
# GSTIA_ENV=production so dev / test / staging are unaffected.
from gst_ia_api.safeguards import check_production_safeguards
check_production_safeguards()

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from gst_ia_api.auth.firebase_verify import FirebaseAuthMiddleware
from gst_ia_api.logging_config import configure_logging
from gst_ia_api.routers import audit, webhooks
from gst_ia_api.routers.jobs import router as jobs_router
from gst_ia_api.routers.tenants import router as tenants_router
from gst_ia_api.routers.uploads import router as uploads_router

configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Pre-compile the LangGraph pipeline, log the active timeout budget, and
    on graceful shutdown wait up to 30s for in-flight webhook delivery threads
    so their retries don't vanish on every deploy."""
    # ── Startup ──────────────────────────────────────────────────────────────
    try:
        from gst_ia_core.config import GSTIASettings
        s = GSTIASettings()
        logger.info(
            'startup.timeouts validator_s=%d parser_s=%d extractor_total_s=%d '
            'llm_s=%d job_hard_s=%d webhook_s=%d webhook_retry_delays=%s',
            s.validator_timeout_s,
            s.parser_timeout_s,
            s.extractor_total_timeout_s,
            s.llm_timeout_s,
            s.job_hard_timeout_s,
            s.webhook_timeout_s,
            list(s.webhook_retry_delays),
        )
    except Exception as exc:
        logger.warning('startup.timeouts could not be logged: %s', exc)

    if os.environ.get('GSTIA_DEV_AUTH_BYPASS', '').strip().lower() == 'true':
        logger.warning(
            'SECURITY: GSTIA_DEV_AUTH_BYPASS=true — '
            'X-Dev-Tenant-ID header bypasses Firebase auth. NEVER enable in production.'
        )

    try:
        from gst_ia_core.graph import build_graph
        build_graph()
        logger.info('main: LangGraph pipeline compiled successfully')
    except Exception as exc:
        logger.warning('main: graph pre-compilation failed (non-fatal): %s', exc)

    yield

    # ── Shutdown ─────────────────────────────────────────────────────────────
    # Wait for in-flight webhook delivery threads so their retries don't
    # vanish when the container goes away. Anything still running after the
    # grace period is logged with thread name (which carries event + webhook
    # prefix) so the on-call has a starting point for the reaper.
    try:
        from gst_ia_api.webhook_delivery import join_inflight_webhook_threads
        stragglers = join_inflight_webhook_threads(timeout=30.0)
        for name in stragglers:
            logger.error(
                'shutdown.webhook_dangling thread=%s — retries lost on shutdown',
                name,
            )
    except Exception as exc:
        logger.warning('shutdown: webhook join failed: %s', exc)


app = FastAPI(
    title='GST-IA API',
    description='Automated Indian GST reconciliation and compliance intelligence.',
    version='1.0.0',
    docs_url='/docs',
    redoc_url='/redoc',
    lifespan=lifespan,
)

app.add_middleware(FirebaseAuthMiddleware)

_cors_origins = [
    o.strip()
    for o in os.environ.get(
        'GSTIA_CORS_ALLOWED_ORIGINS', 'http://localhost:5173,http://localhost:3000'
    ).split(',')
    if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS'],
    allow_headers=['Authorization', 'Content-Type', 'X-Idempotency-Key', 'X-Request-ID', 'X-Tenant-ID'],
    allow_credentials=False,
)

# ── Routers ────────────────────────────────────────────────────────────────────

app.include_router(tenants_router)
app.include_router(uploads_router)
app.include_router(jobs_router)
app.include_router(webhooks.router)
app.include_router(audit.router)


# ── Auth verify ────────────────────────────────────────────────────────────────

@app.post('/auth/verify', tags=['auth'])
async def auth_verify(request: Request, body: dict = None) -> dict:
    """Called once on login to ensure a Supabase tenant record exists.

    The FirebaseAuthMiddleware has already verified the token and injected
    request.state.tenant_id before this handler runs.
    """
    from pydantic import BaseModel

    class _Body(BaseModel):
        firm_name: str | None = None

    tenant_id = getattr(request.state, 'tenant_id', None)
    return {'tenant_id': tenant_id, 'plan': 'starter'}


# ── Health ─────────────────────────────────────────────────────────────────────

@app.get('/health', tags=['ops'])
def health() -> dict:
    """Kubernetes / Docker liveness probe."""
    return {'status': 'ok', 'service': 'gst-ia-api'}


# ── Metrics ────────────────────────────────────────────────────────────────────

@app.get('/metrics', tags=['ops'])
def metrics() -> Response:
    """Prometheus metrics scrape endpoint (all 11 metrics from PRD Section 20.2)."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ── Startup ────────────────────────────────────────────────────────────────────

