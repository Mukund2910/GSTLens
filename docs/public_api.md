# GST-IA Public API Reference

Base URL: `https://api.yourdomain.com` (or `http://localhost:8000` for local dev)

All endpoints except `/health` and `/metrics` require `Authorization: Bearer <JWT>`.

---

## Authentication

### POST /tenants
Create a new tenant.

**Request**
```json
{"name": "CA Patel & Associates", "plan": "professional"}
```

**Response 201**
```json
{"tenant_id": "aaaaaaaa-...", "plan": "professional"}
```

### POST /tenants/{tenant_id}/keys
Generate an API key for a tenant.

**Response 200**
```json
{"key": "3a8f...64-hex-chars..."}
```
> The raw key is shown only once. Store it securely.

### GET /tenants/{tenant_id}
Get tenant details.

---

## Jobs

### POST /jobs
Submit an analysis job.

**Request**
```json
{
  "tenant_id": "ignored (comes from JWT)",
  "client_id": "client-uuid",
  "task_type": "GSTR2B_RECONCILE",
  "period": "032024",
  "gstr2b_key": "uploads/tenant/client/job/abc123",
  "pr_key": "uploads/tenant/client/job/def456",
  "idempotency_key": "optional-stable-key"
}
```

**Supported task_type values**

| Value | Description |
|-------|-------------|
| `GSTR2B_RECONCILE` | Match PR vs GSTR-2B |
| `VENDOR_RISK_SCORE` | Vendor reliability scoring |
| `CASH_FLOW_IMPACT` | ITC cash-flow projection |
| `NOTICE_RESPONSE_DRAFT` | Draft notice response |
| `FILING_CONSISTENCY_CHECK` | Cross-validate filings |
| `PURCHASE_REGISTER_AUDIT` | Full PR audit |
| `MULTI_PERIOD_TREND` | 6-month ITC trend |
| `RCM_LIABILITY_CHECK` | Reverse-charge liability |
| `ISD_DISTRIBUTION_CHECK` | ISD distribution check |

**Response 202**
```json
{
  "job_id": "uuid",
  "status": "queued",
  "deduplicated": false,
  "created_at": "2024-03-15T08:00:00Z"
}
```

If `idempotency_key` matches an existing non-expired job: `deduplicated: true` and the existing `job_id` is returned.

### GET /jobs/{job_id}
Poll job status.

**Response 200**
```json
{
  "job_id": "uuid",
  "status": "complete",
  "created_at": "2024-03-15T08:00:00Z",
  "result": {
    "task_type": "GSTR2B_RECONCILE",
    "matched_count": 312,
    "itc_safe_inr": "284120.00",
    "itc_at_risk_inr": "84320.00",
    "itc_pending_confirmation_inr": "12000.00",
    "match_results": [...]
  }
}
```

**Status values:** `queued` → `processing` → `complete` | `failed`

Returns **403** if the JWT tenant does not own the job.
Returns **404** if the job does not exist.

---

## File Upload

### POST /uploads
Upload a GSTR-2B JSON or purchase register file.

**Request** `multipart/form-data`
- `file`: the file (max 50MB)
- `tenant_id`: owner tenant
- `client_id`: which client this file belongs to
- `file_type`: `gstr2b` | `purchase_register` | `notice_pdf` | `gstr1` | `gstr3b`

**Response 200**
```json
{"s3_key": "uploads/tenant/client/job/abc123", "filename": "gstr2b_mar24.json"}
```

---

## Health & Metrics

### GET /health
No authentication required.
```json
{"status": "ok", "service": "gst-ia-api"}
```

### GET /metrics
No authentication required. Returns Prometheus text format.

---

## Error Codes

All errors return `{"detail": "..."}` with HTTP 4xx/5xx.

| HTTP | Condition |
|------|-----------|
| 403 | Missing or invalid JWT; cross-tenant access attempt |
| 404 | Job or tenant not found |
| 422 | Request validation failure |
| 429 | Rate limit exceeded (plan quota) |
| 500 | Internal server error |
