-- GST-IA Core — PostgreSQL initialisation
-- Audit events table: append-only, monthly partitions, 3-year retention

-- ── Audit Events ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS audit_events (
    id           UUID        DEFAULT gen_random_uuid(),
    tenant_id    UUID        NOT NULL,
    client_id    UUID,
    actor_id     UUID        NOT NULL,
    event_type   TEXT        NOT NULL,
    entity_type  TEXT,
    entity_id    UUID,
    event_data   JSONB       NOT NULL,   -- Full snapshot at time of event
    ip_address   INET,
    created_at   TIMESTAMPTZ DEFAULT now(),
    -- A partitioned table's PRIMARY KEY must include every partition-key column,
    -- so the key is (id, created_at) rather than id alone.
    PRIMARY KEY (id, created_at)
) PARTITION BY RANGE (created_at);

-- Enforced at database level: no updates, no deletes
CREATE RULE no_update_audit AS ON UPDATE TO audit_events DO INSTEAD NOTHING;
CREATE RULE no_delete_audit AS ON DELETE TO audit_events DO INSTEAD NOTHING;

-- ── Monthly Partitions (pre-create 3 years of partitions) ─────────────────────

CREATE TABLE IF NOT EXISTS audit_events_2024_01
    PARTITION OF audit_events FOR VALUES FROM ('2024-01-01') TO ('2024-02-01');
CREATE TABLE IF NOT EXISTS audit_events_2024_02
    PARTITION OF audit_events FOR VALUES FROM ('2024-02-01') TO ('2024-03-01');
CREATE TABLE IF NOT EXISTS audit_events_2024_03
    PARTITION OF audit_events FOR VALUES FROM ('2024-03-01') TO ('2024-04-01');
CREATE TABLE IF NOT EXISTS audit_events_2024_04
    PARTITION OF audit_events FOR VALUES FROM ('2024-04-01') TO ('2024-05-01');
CREATE TABLE IF NOT EXISTS audit_events_2024_05
    PARTITION OF audit_events FOR VALUES FROM ('2024-05-01') TO ('2024-06-01');
CREATE TABLE IF NOT EXISTS audit_events_2024_06
    PARTITION OF audit_events FOR VALUES FROM ('2024-06-01') TO ('2024-07-01');
CREATE TABLE IF NOT EXISTS audit_events_2024_07
    PARTITION OF audit_events FOR VALUES FROM ('2024-07-01') TO ('2024-08-01');
CREATE TABLE IF NOT EXISTS audit_events_2024_08
    PARTITION OF audit_events FOR VALUES FROM ('2024-08-01') TO ('2024-09-01');
CREATE TABLE IF NOT EXISTS audit_events_2024_09
    PARTITION OF audit_events FOR VALUES FROM ('2024-09-01') TO ('2024-10-01');
CREATE TABLE IF NOT EXISTS audit_events_2024_10
    PARTITION OF audit_events FOR VALUES FROM ('2024-10-01') TO ('2024-11-01');
CREATE TABLE IF NOT EXISTS audit_events_2024_11
    PARTITION OF audit_events FOR VALUES FROM ('2024-11-01') TO ('2024-12-01');
CREATE TABLE IF NOT EXISTS audit_events_2024_12
    PARTITION OF audit_events FOR VALUES FROM ('2024-12-01') TO ('2025-01-01');

CREATE TABLE IF NOT EXISTS audit_events_2025_01
    PARTITION OF audit_events FOR VALUES FROM ('2025-01-01') TO ('2025-02-01');
CREATE TABLE IF NOT EXISTS audit_events_2025_02
    PARTITION OF audit_events FOR VALUES FROM ('2025-02-01') TO ('2025-03-01');
CREATE TABLE IF NOT EXISTS audit_events_2025_03
    PARTITION OF audit_events FOR VALUES FROM ('2025-03-01') TO ('2025-04-01');
CREATE TABLE IF NOT EXISTS audit_events_2025_04
    PARTITION OF audit_events FOR VALUES FROM ('2025-04-01') TO ('2025-05-01');
CREATE TABLE IF NOT EXISTS audit_events_2025_05
    PARTITION OF audit_events FOR VALUES FROM ('2025-05-01') TO ('2025-06-01');
CREATE TABLE IF NOT EXISTS audit_events_2025_06
    PARTITION OF audit_events FOR VALUES FROM ('2025-06-01') TO ('2025-07-01');
CREATE TABLE IF NOT EXISTS audit_events_2025_07
    PARTITION OF audit_events FOR VALUES FROM ('2025-07-01') TO ('2025-08-01');
CREATE TABLE IF NOT EXISTS audit_events_2025_08
    PARTITION OF audit_events FOR VALUES FROM ('2025-08-01') TO ('2025-09-01');
CREATE TABLE IF NOT EXISTS audit_events_2025_09
    PARTITION OF audit_events FOR VALUES FROM ('2025-09-01') TO ('2025-10-01');
CREATE TABLE IF NOT EXISTS audit_events_2025_10
    PARTITION OF audit_events FOR VALUES FROM ('2025-10-01') TO ('2025-11-01');
CREATE TABLE IF NOT EXISTS audit_events_2025_11
    PARTITION OF audit_events FOR VALUES FROM ('2025-11-01') TO ('2025-12-01');
CREATE TABLE IF NOT EXISTS audit_events_2025_12
    PARTITION OF audit_events FOR VALUES FROM ('2025-12-01') TO ('2026-01-01');

CREATE TABLE IF NOT EXISTS audit_events_2026_01
    PARTITION OF audit_events FOR VALUES FROM ('2026-01-01') TO ('2026-02-01');
CREATE TABLE IF NOT EXISTS audit_events_2026_02
    PARTITION OF audit_events FOR VALUES FROM ('2026-02-01') TO ('2026-03-01');
CREATE TABLE IF NOT EXISTS audit_events_2026_03
    PARTITION OF audit_events FOR VALUES FROM ('2026-03-01') TO ('2026-04-01');
CREATE TABLE IF NOT EXISTS audit_events_2026_04
    PARTITION OF audit_events FOR VALUES FROM ('2026-04-01') TO ('2026-05-01');
CREATE TABLE IF NOT EXISTS audit_events_2026_05
    PARTITION OF audit_events FOR VALUES FROM ('2026-05-01') TO ('2026-06-01');
CREATE TABLE IF NOT EXISTS audit_events_2026_06
    PARTITION OF audit_events FOR VALUES FROM ('2026-06-01') TO ('2026-07-01');
CREATE TABLE IF NOT EXISTS audit_events_2026_07
    PARTITION OF audit_events FOR VALUES FROM ('2026-07-01') TO ('2026-08-01');
CREATE TABLE IF NOT EXISTS audit_events_2026_08
    PARTITION OF audit_events FOR VALUES FROM ('2026-08-01') TO ('2026-09-01');
CREATE TABLE IF NOT EXISTS audit_events_2026_09
    PARTITION OF audit_events FOR VALUES FROM ('2026-09-01') TO ('2026-10-01');
CREATE TABLE IF NOT EXISTS audit_events_2026_10
    PARTITION OF audit_events FOR VALUES FROM ('2026-10-01') TO ('2026-11-01');
CREATE TABLE IF NOT EXISTS audit_events_2026_11
    PARTITION OF audit_events FOR VALUES FROM ('2026-11-01') TO ('2026-12-01');
CREATE TABLE IF NOT EXISTS audit_events_2026_12
    PARTITION OF audit_events FOR VALUES FROM ('2026-12-01') TO ('2027-01-01');

-- Catch-all for events outside the pre-created range
CREATE TABLE IF NOT EXISTS audit_events_default
    PARTITION OF audit_events DEFAULT;

-- ── Indexes ───────────────────────────────────────────────────────────────────

CREATE INDEX IF NOT EXISTS idx_audit_tenant
    ON audit_events (tenant_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_audit_client
    ON audit_events (client_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_audit_event_type
    ON audit_events (event_type, created_at DESC);

-- ── Row Level Security (applied in Phase 19) ─────────────────────────────────

-- ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
-- CREATE POLICY audit_tenant_isolation ON audit_events
--     USING (tenant_id = current_setting('app.tenant_id')::uuid);
