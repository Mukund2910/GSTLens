from __future__ import annotations

from decimal import Decimal
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class GSTIASettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix='GSTIA_', env_file='.env', extra='ignore')

    # LLM
    google_api_key: Optional[str] = None
    ollama_base_url: str = 'http://localhost:11434'
    enable_ollama_fallback: bool = True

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

    # Timeouts (seconds)
    validator_timeout_s: int = 5
    parser_timeout_s: int = 15
    extractor_total_timeout_s: int = 45
    llm_timeout_s: int = 30
    job_hard_timeout_s: int = 300

    # Security
    jwt_secret_key: str = 'dev_secret_change_in_production'
    jwt_algorithm: str = 'HS256'
    encryption_key: str = 'dev_encryption_key_change_prod=='
    max_upload_size_bytes: int = 50 * 1024 * 1024  # 50MB

    # Logging
    log_level: str = 'INFO'
    log_json: bool = True
