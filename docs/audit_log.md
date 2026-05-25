# GST-IA Audit Log Reference

GST-IA maintains an append-only audit log for all significant events.

**Retention:** 3 years (regulatory requirement — Income Tax Act + GST Act).
**Immutability:** PostgreSQL rules block UPDATE and DELETE on `audit_events`.
**Scope:** Tenant-isolated — a tenant can only export their own events.

---

## Export Endpoint

### GET /audit/export

Query parameters:

| Parameter | Type | Description |
|-----------|------|-------------|
| `client_id` | UUID | Filter by client (optional) |
| `from` | ISO 8601 datetime | Start of range (optional) |
| `to` | ISO 8601 datetime | End of range (optional) |

**Response:** NDJSON stream (`application/x-ndjson`) with `X-Total-Events` header.

```bash
curl "https://api.yourdomain.com/audit/export?from=2024-01-01T00:00:00Z" \
  -H "Authorization: Bearer $TOKEN" \
  --output events.ndjson
```

Each line is a JSON object:
```json
{"id": "uuid", "tenant_id": "...", "actor_id": "...", "event_type": "job.completed", "entity_id": "job-uuid", "event_data": {...}, "created_at": "2024-03-15T08:05:12Z"}
```

---

## Event Types

| Event Type | Fired when |
|-----------|-----------|
| `file.uploaded` | File accepted by upload endpoint |
| `file.rejected` | File rejected by security/validation checks |
| `job.queued` | New analysis job created |
| `job.started` | Celery worker picks up job |
| `job.completed` | Job finishes successfully |
| `job.failed` | Job fails after all retries |
| `result.viewed` | Client retrieves job result |
| `notice.drafted` | Notice response draft created |
| `notice.filed` | Notice response marked as filed |
| `webhook.fired` | Webhook delivery attempted |
| `webhook.delivered` | Webhook acknowledged by receiver |
| `webhook.failed` | Webhook failed after all retries |
| `vendor.risk_changed` | Vendor risk tier changed |
| `api_key.created` | API key generated for tenant |
| `tenant_isolation.violation` | Cross-tenant access attempt blocked |

---

## Database Schema

```sql
CREATE TABLE audit_events (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   UUID        NOT NULL REFERENCES tenants(id),
    client_id   UUID        REFERENCES tenants(id),
    actor_id    UUID        NOT NULL,
    event_type  TEXT        NOT NULL,
    entity_type TEXT,
    entity_id   UUID,
    event_data  JSONB       NOT NULL DEFAULT '{}',
    ip_address  TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
) PARTITION BY RANGE (created_at);

-- Immutability rules
CREATE RULE no_update_audit AS ON UPDATE TO audit_events DO INSTEAD NOTHING;
CREATE RULE no_delete_audit AS ON DELETE TO audit_events DO INSTEAD NOTHING;
```

Monthly partitions are pre-created for 2024–2026. Add new partitions before year-end.

---

## Compliance Notes

- The audit log satisfies Indian GST Rule 57A — electronic records must be preserved for 5+ years (we retain 3 by default; extend `created_at` partition range as needed).
- `tenant_isolation.violation` events should trigger immediate security review.
- Export via streaming NDJSON to handle large date ranges without memory pressure.
