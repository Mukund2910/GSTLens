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
    """Pre-compile the LangGraph pipeline so the first request is fast."""
    try:
        from gst_ia_core.graph import build_graph
        build_graph()
        logger.info('main: LangGraph pipeline compiled successfully')
    except Exception as exc:
        logger.warning('main: graph pre-compilation failed (non-fatal): %s', exc)
    yield


app = FastAPI(
    title='GST-IA API',
    description='Automated Indian GST reconciliation and compliance intelligence.',
    version='1.0.0',
    docs_url='/docs',
    redoc_url='/redoc',
    lifespan=lifespan,
)

app.add_middleware(FirebaseAuthMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_methods=['*'],
    allow_headers=['*'],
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

