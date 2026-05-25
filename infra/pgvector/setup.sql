-- GST-IA Core — pgvector + CDC setup
-- Run AFTER infra/postgres/init.sql

-- ── pgvector Extension ────────────────────────────────────────────────────────

CREATE EXTENSION IF NOT EXISTS vector;

-- ── vendor_history ────────────────────────────────────────────────────────────
-- Written once per vendor per reconciliation run.  CDC trigger fires on INSERT.

CREATE TABLE IF NOT EXISTS vendor_history (
    id                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id           UUID        NOT NULL,
    client_id           UUID        NOT NULL,
    vendor_gstin        TEXT        NOT NULL,
    vendor_name         TEXT,
    period              TEXT        NOT NULL,   -- MMYYYY format
    invoices_in_pr      INTEGER,
    invoices_in_2b      INTEGER,
    itc_at_risk_inr     NUMERIC(15,2),
    itc_matched_inr     NUMERIC(15,2),
    filed_on_time       BOOLEAN,
    match_rate_pct      NUMERIC(5,2),
    created_at          TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_vh_client_vendor
    ON vendor_history (client_id, vendor_gstin, period);

-- ── vendor_risk_scores ────────────────────────────────────────────────────────
-- Pre-computed, always current.  Written exclusively by the CDC trigger.

CREATE TABLE IF NOT EXISTS vendor_risk_scores (
    tenant_id               UUID        NOT NULL,
    client_id               UUID        NOT NULL,
    vendor_gstin            TEXT        NOT NULL,
    vendor_name             TEXT,
    risk_tier               TEXT        NOT NULL,   -- HIGH / MEDIUM / LOW
    match_rate_pct          NUMERIC(5,2),
    months_analysed         INTEGER,
    total_itc_at_risk_inr   NUMERIC(15,2),
    last_updated            TIMESTAMPTZ DEFAULT now(),
    PRIMARY KEY (tenant_id, client_id, vendor_gstin)
);

-- ── CDC Trigger — update_vendor_risk_score ────────────────────────────────────
-- Fires on every INSERT to vendor_history.
-- Aggregates the last 6 months for (client_id, vendor_gstin) and UPSERTs
-- vendor_risk_scores.  Risk tier is deterministic:
--   HIGH   = avg match_rate < 70 % OR ≥ 2 late filings in window
--   MEDIUM = avg match_rate < 90 % OR exactly 1 late filing
--   LOW    = everything else

CREATE OR REPLACE FUNCTION update_vendor_risk_score()
RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO vendor_risk_scores (
        tenant_id, client_id, vendor_gstin,
        risk_tier, match_rate_pct, months_analysed,
        total_itc_at_risk_inr, last_updated
    )
    SELECT
        NEW.tenant_id,
        NEW.client_id,
        NEW.vendor_gstin,
        CASE
            WHEN AVG(match_rate_pct) < 70
              OR SUM(CASE WHEN NOT filed_on_time THEN 1 ELSE 0 END) >= 2
                THEN 'HIGH'
            WHEN AVG(match_rate_pct) < 90
              OR SUM(CASE WHEN NOT filed_on_time THEN 1 ELSE 0 END) = 1
                THEN 'MEDIUM'
            ELSE 'LOW'
        END,
        AVG(match_rate_pct),
        COUNT(*),
        SUM(itc_at_risk_inr),
        now()
    FROM vendor_history
    WHERE client_id   = NEW.client_id
      AND vendor_gstin = NEW.vendor_gstin
      AND period >= to_char(now() - INTERVAL '6 months', 'MMYYYY')
    ON CONFLICT (tenant_id, client_id, vendor_gstin)
    DO UPDATE SET
        risk_tier             = EXCLUDED.risk_tier,
        match_rate_pct        = EXCLUDED.match_rate_pct,
        months_analysed       = EXCLUDED.months_analysed,
        total_itc_at_risk_inr = EXCLUDED.total_itc_at_risk_inr,
        last_updated          = now();

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER vendor_risk_cdc
    AFTER INSERT ON vendor_history
    FOR EACH ROW EXECUTE FUNCTION update_vendor_risk_score();

-- ── notice_embeddings ─────────────────────────────────────────────────────────
-- Stores drafted notice responses + their embeddings for retrieval.
-- Retrieval query filters outcome = 'accepted' — only proven responses
-- are used as few-shot examples in the Drafter prompt.
-- Embedding model: Gemini text-embedding-004 → vector(768)

CREATE TABLE IF NOT EXISTS notice_embeddings (
    id                  UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id           UUID    NOT NULL,
    job_id              UUID    NOT NULL,
    notice_type         TEXT    NOT NULL,
    discrepancy_text    TEXT    NOT NULL,
    issuing_zone        TEXT,
    tax_period          TEXT,
    embedding           vector(768) NOT NULL,
    drafted_response    TEXT    NOT NULL,
    outcome             TEXT    NOT NULL DEFAULT 'pending',  -- accepted/rejected/pending
    outcome_set_at      TIMESTAMPTZ,
    created_at          TIMESTAMPTZ DEFAULT now()
);

-- ivfflat index: cosine similarity, lists=100 (tuned for 10k–100k rows)
CREATE INDEX IF NOT EXISTS idx_notice_emb
    ON notice_embeddings
    USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);

-- Fast filter by type + outcome before vector scan
CREATE INDEX IF NOT EXISTS idx_notice_type_outcome
    ON notice_embeddings (notice_type, outcome);

-- ── Row Level Security (applied in Phase 19) ─────────────────────────────────

-- ALTER TABLE vendor_history         ENABLE ROW LEVEL SECURITY;
-- ALTER TABLE vendor_risk_scores      ENABLE ROW LEVEL SECURITY;
-- ALTER TABLE notice_embeddings       ENABLE ROW LEVEL SECURITY;
