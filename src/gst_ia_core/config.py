from __future__ import annotations

from decimal import Decimal
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class GSTIASettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix='GSTIA_', env_file='.env', extra='ignore')

    # LLM
    google_api_key: Optional[str] = None

    # Database
    database_url: str = 'postgresql+asyncpg://gstia:gstia@localhost:5432/gstia'
    database_url_replica: Optional[str] = None
    db_pool_size: int = 20
    db_max_overflow: int = 10

    # Redis
    redis_url: str = 'redis://localhost:6379/0'
    redis_max_connections: int = 50
    raw_row_ttl_seconds: int = 3600

    # Storage
    s3_bucket: str = 'gst-ia-files'
    s3_endpoint_url: Optional[str] = None
    file_retention_days: int = 30
    audit_retention_years: int = 3  # Regulatory requirement

    # Matching thresholds
    fuzzy_invoice_threshold: int = 90
    probable_match_threshold: int = 85
    probable_match_date_window_days: int = 45
    amount_tolerance_inr: Decimal = Decimal('1.00')

    # Memory
    max_invoices_default: int = 10_000
    max_invoices_hard_ceiling: int = 50_000
    worker_memory_limit_mb: int = 300

    # Webhooks
    webhook_timeout_s: int = 10
    webhook_max_retries: int = 3
    webhook_retry_delays: list[int] = [30, 120, 300]
    high_risk_alert_threshold_inr: Decimal = Decimal('50000')

    # Vector DB
    vector_embedding_model: str = 'models/text-embedding-004'
    vector_embedding_dim: int = 768
    notice_similarity_top_k: int = 3

    # ── Timeouts (seconds) ────────────────────────────────────────────────────
    # All four budget against each other; raising one without thinking about
    # the chain is how production hides bugs. Budgeting math (worst case):
    #
    #   validator_timeout_s (15)
    #     magic-byte + GSTIN-regex sniffing on the upload. 5s was too tight
    #     once `build_preview` (30 rows × every sheet) joined the validator
    #     fan-out — large workbooks with 10+ sheets push past 5s.
    #
    #   parser_timeout_s (60)
    #     one parser end-to-end. PR parser worst case = openpyxl read_only on
    #     a 10k-row Excel (~10s) + LLM column detection on an unknown layout
    #     (~5–15s for gemini-2.5-pro, paid tier) + Stage 5 validation (~3s) +
    #     buffer. 15s missed the worst case; 60s covers it.
    #
    #   extractor_total_timeout_s (180)
    #     all parsers running concurrently. = parser_timeout_s × 3 (gstr2b +
    #     pr + notice_pdf) with no margin so a single slow OCR doesn't drag
    #     the others to failure. 45s × 3 = 135s plus an extractor coordination
    #     buffer = 180s.
    #
    #   job_hard_timeout_s (600)
    #     extractor (180) + LLM analysis layers via LLMRouter — primary call,
    #     Layer 2 consistency check, Layer 3 reviewer ≈ 3 × llm_timeout_s
    #     (90s) + result builder enrichment (vendor_communicator at ~30s) +
    #     audit + webhook fire spawn (~10s) + buffer. Sum ≈ 350s; 600s
    #     leaves headroom for the long-tail without letting jobs run all day.
    validator_timeout_s: int = 15
    parser_timeout_s: int = 60
    extractor_total_timeout_s: int = 180
    llm_timeout_s: int = 30
    job_hard_timeout_s: int = 600

    # Security
    jwt_secret_key: str = 'dev_secret_change_in_production'
    jwt_algorithm: str = 'HS256'
    encryption_key: str = 'dev_encryption_key_change_prod=='
    max_upload_size_bytes: int = 50 * 1024 * 1024  # 50MB

    # CORS
    # Comma-separated allowed origins. Default covers local Vite dev server.
    # Add your Vercel production URL here before going live.
    cors_allowed_origins: str = 'http://localhost:5173,http://localhost:3000'

    # Dev tooling (never enable in production — safeguards.py enforces this)
    dev_auth_bypass: bool = False

    # Logging
    log_level: str = 'INFO'
    log_json: bool = True
