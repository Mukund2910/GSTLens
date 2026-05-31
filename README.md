# GST-IA — Automated Indian GST Intelligence

Production-grade Python library + API that automates Indian GST compliance for CA firms: reconciling GSTR-2B vs purchase registers, scoring vendor reliability, computing ITC at risk in INR, drafting notice responses, and delivering proactive intelligence.

## Quick Start (5 minutes to first job)

### Prerequisites
- Docker ≥ 24 and Docker Compose ≥ 2.20
- Python 3.11+ (for local development only)

### End-to-end dev (backend + frontend)

```bash
# Copy and fill env files (first time only)
cp .env.example .env
cp frontend/.env.example frontend/.env

# Start Docker stack, wait for /health, then launch Vite dev server
make dev-full
```

Open **<http://localhost:5173>** — login page loads. Backend API at **<http://localhost:8000/docs>**.  
See [docs/manual_test_walkthrough.md](docs/manual_test_walkthrough.md) for numbered E2E test steps.

### Backend only

```bash
make dev
```

This starts the full stack (API + 16 Celery workers + PostgreSQL + Redis + MinIO + Nginx) and runs the migrations. Once you see `api_1 | INFO: Application startup complete`, the API is ready.

### Submit your first job

```bash
# 1. Create a tenant
curl -X POST http://localhost:8000/tenants \
  -H 'Content-Type: application/json' \
  -d '{"name": "My CA Firm", "plan": "professional"}'
# → {"tenant_id": "...", "plan": "professional"}

# 2. Generate a JWT (replace TENANT_ID and SECRET with your values)
python -c "
from gst_ia_api.auth import create_access_token
print(create_access_token('TENANT_ID', plan='professional', secret_key='dev_secret_change_in_production'))
"

# 3. Submit a reconciliation job
curl -X POST http://localhost:8000/jobs \
  -H 'Authorization: Bearer YOUR_TOKEN' \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id": "TENANT_ID", "client_id": "CLIENT_UUID", "task_type": "GSTR2B_RECONCILE"}'
# → {"job_id": "...", "status": "queued"}

# 4. Poll for result
curl http://localhost:8000/jobs/JOB_ID \
  -H 'Authorization: Bearer YOUR_TOKEN'
```

## Architecture

```
Client → Nginx → FastAPI (uvicorn) → Celery Workers
                     |                      |
                  Redis                PostgreSQL 15
                  (queue)              (+ pgvector + RLS)
                                           |
                                        MinIO (S3)
```

**Core pipeline:** LangGraph DAG — `InputValidator → Planner → Extractor → Reconciler|Drafter → Analyst → BuildResult`

**LLM fallback order:** Gemini 2.5 Flash → Flash-Lite → Pro (free tiers first; Pro only on cooldown escalation). No local-model fallback.

## Supported Task Types

| Task Type | Description |
|-----------|-------------|
| `GSTR2B_RECONCILE` | Match purchase register vs GSTR-2B, compute ITC at risk |
| `VENDOR_RISK_SCORE` | Score vendor GSTIN reliability (HIGH/MEDIUM/LOW) |
| `CASH_FLOW_IMPACT` | Project ITC cash-flow impact |
| `NOTICE_RESPONSE_DRAFT` | Draft GST notice response (ASMT-10, DRC-01, DRC-03, DRC-07, REG-03, ADJ-01) |
| `FILING_CONSISTENCY_CHECK` | Cross-validate GSTR-1 vs GSTR-3B vs 2B |
| `PURCHASE_REGISTER_AUDIT` | Full audit of PR — duplicates, GSTINs, RCM |
| `MULTI_PERIOD_TREND` | ITC trend over 6 months |
| `RCM_LIABILITY_CHECK` | Identify reverse-charge liability |
| `ISD_DISTRIBUTION_CHECK` | Validate ISD distribution |

## Development

```bash
make test           # Run full test suite (1182 tests)
make test-accuracy  # Run golden accuracy tests (≥ 99% required)
make lint           # ruff + mypy
make migrate        # Run Alembic migrations
make metrics        # View Prometheus metrics at http://localhost:9090
make grafana        # Open Grafana dashboard at http://localhost:3000
```

## Environment Variables

Copy `.env.example` to `.env` and set:

```
DATABASE_URL=postgresql+asyncpg://gst_ia:secret@postgres:5432/gst_ia
DATABASE_URL_REPLICA=postgresql+asyncpg://gst_ia:secret@postgres:5432/gst_ia
REDIS_URL=redis://redis:6379/0
MINIO_ENDPOINT=minio:9000
MINIO_ACCESS_KEY=minioadmin
MINIO_SECRET_KEY=minioadmin123
JWT_SECRET_KEY=change_this_in_production_min_32_chars
GEMINI_API_KEY=your_google_api_key
```

## Performance Targets

| Metric | Target | Measured |
|--------|--------|---------|
| P95 job duration | < 60s | Locust: `tests/load/locustfile.py` |
| Reconciliation accuracy | ≥ 99% | Golden set: `tests/accuracy/` |
| Concurrent users | 100 | Locust load test |
| Input validation | < 200ms | Unit test enforced |
| CDC trigger lag | < 100ms | Unit test enforced |

## Security

- JWT HS256 on all endpoints (except `/health`, `/metrics`)
- Per-tenant PostgreSQL RLS (`SET LOCAL app.tenant_id`)
- AES-256-GCM field encryption for PII (GSTIN, PAN, email)
- HMAC-SHA256 signed webhooks
- 3-plan rate limiting (60/300/1000 rpm)
- All 6 tenant isolation scenarios tested (PRD Section 24.3)

## Documentation

- [Public API Reference](docs/public_api.md)
- [Webhooks Guide](docs/webhooks.md)
- [Audit Log Reference](docs/audit_log.md)
- [Deployment Guide](docs/deployment.md)

## Licence

Proprietary — all rights reserved.
# GSTLens
