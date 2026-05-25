# GST-IA Deployment Guide

## Prerequisites

- Docker ≥ 24 and Docker Compose ≥ 2.20
- 4 CPU cores, 8 GB RAM minimum (production: 8 CPU / 16 GB)
- PostgreSQL 15 with pgvector extension
- Redis 7+
- MinIO (or any S3-compatible object store)

---

## Local Development

```bash
cp .env.example .env   # edit values
make dev               # starts full stack
```

Services after `make dev`:

| Service | URL |
|---------|-----|
| API | http://localhost:8000 |
| MinIO console | http://localhost:9001 |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 |

---

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `DATABASE_URL` | ✓ | Primary DB (`postgresql+asyncpg://...`) |
| `DATABASE_URL_REPLICA` | ✓ | Read replica (may equal primary) |
| `REDIS_URL` | ✓ | Redis queue (`redis://host:6379/0`) |
| `MINIO_ENDPOINT` | ✓ | MinIO host:port |
| `MINIO_ACCESS_KEY` | ✓ | MinIO access key |
| `MINIO_SECRET_KEY` | ✓ | MinIO secret key |
| `JWT_SECRET_KEY` | ✓ | HS256 signing secret (≥ 32 chars) |
| `GEMINI_API_KEY` | ✓ | Google Gemini API key |
| `OLLAMA_BASE_URL` | | Ollama fallback URL (default: `http://ollama:11434`) |
| `LOG_LEVEL` | | `INFO` (default) \| `DEBUG` \| `WARNING` |
| `RATE_LIMIT_STARTER` | | Requests/min for starter plan (default: 60) |
| `RATE_LIMIT_PROFESSIONAL` | | Requests/min for professional plan (default: 300) |
| `RATE_LIMIT_ENTERPRISE` | | Requests/min for enterprise plan (default: 1000) |

---

## Database Migrations

```bash
make migrate           # applies all pending Alembic migrations
```

Run migrations before starting the API on every deploy. Migrations are idempotent.

### Partition maintenance

`audit_events` is range-partitioned by `created_at` (monthly). Pre-create partitions before year-end:

```sql
CREATE TABLE audit_events_2027_01
    PARTITION OF audit_events
    FOR VALUES FROM ('2027-01-01') TO ('2027-02-01');
-- repeat for each month
```

---

## Production Docker Compose

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

`docker-compose.prod.yml` overrides:
- `restart: always` on all services
- Nginx TLS termination (mount cert at `/etc/nginx/certs/`)
- 16 Celery workers (`--concurrency 16`)
- Resource limits (API: 2 CPU / 2 GB; workers: 1 CPU / 1 GB each)

---

## Celery Workers

Workers are started automatically by Docker Compose. To scale manually:

```bash
docker compose up -d --scale celery_worker=32
```

Worker concurrency is controlled by `--concurrency` in `docker-compose.yml`. Default: 16.

### Queues

| Queue | Purpose |
|-------|---------|
| `default` | All analysis jobs |
| `webhooks` | Webhook delivery retries |
| `cdc` | CDC trigger processing |

---

## Nginx

Nginx sits in front of FastAPI and handles:
- TLS termination
- Rate limiting at the network layer (complement to app-level limits)
- Static asset serving (Grafana proxy)

Config: `infra/nginx/nginx.conf`

---

## Observability

### Prometheus

Scrape config (`infra/prometheus/prometheus.yml`):

```yaml
scrape_configs:
  - job_name: gst_ia_api
    static_configs:
      - targets: ['api:8000']
    metrics_path: /metrics
    scrape_interval: 15s
```

Alert rules: `infra/prometheus/alerts.yml` — 8 rules covering job failures, LLM exhaustion, tenant isolation violations, queue depth, webhook failures, CDC lag, memory, and P95 job duration.

### Grafana

Dashboard JSON: `infra/grafana/dashboards/gst_ia_dashboard.json`

Import via Grafana UI: **Dashboards → Import → Upload JSON**.

Default login: `admin / admin` (change immediately).

### Structured logs

All API and worker logs are emitted as JSON (structlog). Each request log includes `correlation_id` and `tenant_id`.

Recommended: ship logs to a centralised store (e.g., Loki, CloudWatch, Datadog) by tailing Docker container stdout.

---

## Health Check

```bash
curl http://localhost:8000/health
# {"status": "ok", "service": "gst-ia-api"}
```

Use this endpoint for load-balancer and orchestrator liveness probes.

---

## Security Checklist

- [ ] Rotate `JWT_SECRET_KEY` (≥ 32 random chars)
- [ ] Rotate `MINIO_SECRET_KEY`
- [ ] Enable PostgreSQL SSL (`?ssl=require` in `DATABASE_URL`)
- [ ] Restrict MinIO to internal network only
- [ ] Set `ALLOWED_HOSTS` in Nginx to your domain
- [ ] Enable Prometheus basic auth or network-restrict `/metrics`
- [ ] Review and tighten PostgreSQL RLS policies before go-live
- [ ] Set up automated partition pre-creation (cron, last week of each month)

---

## Backup and Recovery

- **PostgreSQL**: use `pg_dump` or continuous WAL archiving (pgBackRest / Barman). Retain ≥ 3 years for audit compliance.
- **MinIO**: enable bucket versioning + replication to a second region.
- **Redis**: Redis is a cache/queue only — no persistent state requires backup.

---

## Upgrading

1. Pull new image / checkout new tag.
2. Run `make migrate` (zero-downtime migrations only — no breaking schema changes).
3. Restart API containers (`docker compose up -d api`).
4. Restart Celery workers (`docker compose up -d celery_worker`).
5. Verify `/health` returns `ok`.
