# Production Bring-Up Checklist

This file is the canonical list of things an operator must confirm *before*
the first production deploy and the known operational gaps that follow from
choices the codebase has accepted on purpose. Each entry lists the problem,
the fix path, and what reads as broken in the meantime so on-call has a
short answer.

---

## Required overrides before first prod deploy

These have unsafe defaults in `.env.example`. The startup safeguards in
`src/gst_ia_api/safeguards.py` refuse to boot when any of these still equal
the placeholder AND `GSTIA_ENV=production` — but only the operator can
populate the right values.

| Variable | Refuse-boot guard | Required action |
|---|---|---|
| `JWT_SECRET_KEY` | yes | Generate a 32+ byte high-entropy secret; never reuse the dev string `dev_secret_change_in_production` |
| `GSTIA_S3_BUCKET` | yes | Set to the actual bucket name in the target environment (eg. `gstia-prod-uploads-ap-south-1`); the placeholder `gst-ia-files` is rejected |
| `GSTIA_ENCRYPTION_KEY` | no (todo) | 32-byte base64 key for envelope-encrypted columns; the dev placeholder is *not* checked yet — see Gap A below |
| `FIREBASE_SERVICE_ACCOUNT_JSON` | no | Either set the inlined service-account JSON or run the container on a GCP host with Application Default Credentials. Without one of the two, every authenticated request fails 403 |

---

## Known operational gaps (accepted, documented, scheduled)

### Gap A — Webhook delivery does not survive instance shutdown

**Status:** real gap. Not handled elsewhere.

**Behaviour:** `_update_job → _fire_job_status_webhooks` spawns a `threading.Thread(daemon=True)` per registered subscriber to run
`deliver_webhook_with_retry` (30s / 120s / 300s schedule). On Cloud Run a
SIGTERM during scaledown gives the container ~10 s before SIGKILL. Daemon
threads die when the interpreter exits, so any retry that was mid-backoff
vanishes with no further attempts and no audit row.

**Audit trail today:**
- `_update_job` writes the job status row and increments the
  `gst_ia_llm_calls_total` / `jobs_total` metric.
- `webhook_deliveries_total{status="delivered" | "failed"}` is incremented
  by `fire_webhook` per attempt.
- **There is no `audit_events` row for webhook delivery success or
  failure**, so once a daemon thread dies mid-retry there is no replayable
  record.

**Failure surface:** transient 5xx from the CA's webhook receiver that the
retry chain would have recovered from is silently dropped if the instance
scales down within 450 s of the original fire. Customer sees the job
complete in the API but never sees the JOB_COMPLETED webhook.

**What is in place now (cheap half of the fix):**

- `dispatch_webhook_async` in `src/gst_ia_api/webhook_delivery.py` writes an
  `audit_events` row with `event_type='webhook.attempt_started'` *before*
  spawning the delivery thread. On terminal success it writes
  `webhook.delivered`; on terminal failure it writes `webhook.failed`
  (with an `error` field on the rare path where an exception escapes the
  retry loop). The dispatcher tracks every thread it spawns in a
  module-level set.
- `join_inflight_webhook_threads(timeout=30)` is invoked from the FastAPI
  `lifespan` shutdown hook. It waits up to 30 seconds total — not 30
  seconds per thread — for in-flight deliveries to finish. Any thread
  still alive past that point is logged at ERROR with its name (which
  carries the event_type and webhook_id prefix) so on-call has a starting
  point for the reaper described below.

**Reaper query (sketch, not yet implemented):**

Run on a schedule (eg. Celery beat every 5 minutes) against the
`audit_events` table. Find every `webhook.attempt_started` row whose
`created_at` is older than the worst-case retry budget plus a small
margin (`450s` for 30s + 120s + 300s, +60s grace ≈ 510s) and that has no
matching `webhook.delivered` or `webhook.failed` row with the same
`(webhook_id, event_data.job_id, event_data.event_type)`:

```sql
SELECT s.event_data->>'webhook_id'  AS webhook_id,
       s.event_data->>'job_id'      AS job_id,
       s.event_data->>'event_type'  AS event_type,
       s.tenant_id,
       s.created_at                 AS started_at
FROM   audit_events s
WHERE  s.event_type   = 'webhook.attempt_started'
  AND  s.created_at   < now() - INTERVAL '510 seconds'
  AND  NOT EXISTS (
       SELECT 1
       FROM   audit_events t
       WHERE  t.tenant_id  = s.tenant_id
         AND  t.event_type IN ('webhook.delivered', 'webhook.failed')
         AND  t.event_data->>'webhook_id' = s.event_data->>'webhook_id'
         AND  t.event_data->>'job_id'     = s.event_data->>'job_id'
         AND  t.created_at >= s.created_at
  );
```

Each row returned is a dispatch that was killed mid-retry by a pod
shutdown. The reaper replays it by calling `dispatch_webhook_async` again
with the same parameters, which writes a fresh `webhook.attempt_started`
row — the previous orphan stays in the audit log for auditability.

**Migration path (full fix):**

1. When moving from FastAPI BackgroundTasks to Celery (the docker-compose
   stack already provisions a worker + beat + the schedule, and
   `_update_job` is sync so it ports cleanly), move webhook delivery into a
   Celery task. Celery's at-least-once delivery + Redis broker survives
   instance scale-down without needing the reaper.
2. Make the worker container the dispatch path even before the full Celery
   migration — workers do not scale down on every traffic dip the way the
   API instances do, so daemon-thread loss becomes rare instead of routine.
3. Once Celery owns webhook delivery, the reaper query above becomes a
   safety net rather than a primary recovery mechanism.

**Acceptance note:** the daemon-thread + audit-row approach was chosen
knowingly to ship the wiring fix without taking the Celery migration on
the critical path. The shutdown-join + attempt_started audit row close the
silent-loss surface to a known, queryable set of rows. It is fine for the
controlled launch window where instance turnover is rare. It is **not**
the final shape — Celery is.

---

### Gap B — `GSTIA_ENCRYPTION_KEY` has no startup guard

**Status:** real gap. Same shape as JWT_SECRET_KEY — a deploy that forgets to
set it will silently encrypt with the dev placeholder, and the data is then
indistinguishable from data encrypted with a known-public key.

**Fix path:** extend `safeguards.check_production_safeguards` to also refuse
boot when `GSTIA_ENV=production` AND `GSTIA_ENCRYPTION_KEY` equals the dev
placeholder `dev_encryption_key_change_prod==`. The infrastructure for
this check already exists; one more bullet in `safeguards.py` plus one more
test in `tests/unit/test_safeguards.py` closes it.

---

### Gap C — Daemon-thread joinpoint on graceful shutdown

The FastAPI `lifespan` shutdown does not join the in-flight webhook daemon
threads. This is consistent with the BackgroundTasks choice and is paired
with Gap A above. The fix lands at the same migration boundary.

---

## Active configuration log

On startup `main.py` logs the active timeout budget at INFO level. After a
deploy, grep the first 30 seconds of API logs for the line beginning
`main: active timeout budget — validator=…` and confirm it matches the
expected values for the environment. Mis-set timeouts are exactly how
production hides bugs; the log line is the cheapest forcing function.
