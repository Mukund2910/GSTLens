"""SQLAlchemy ORM models for all GST-IA database tables.

Tables:
  tenants            — CA firm accounts (encrypted GSTIN/PAN/contact_email)
  api_keys           — hashed API keys per tenant
  analysis_jobs      — one row per submitted job (encrypted result_json)
  vendor_history     — monthly vendor reconciliation history (permanent)
  vendor_risk_scores — pre-computed risk tier per vendor (CDC-updated)
  webhooks           — registered delivery endpoints per tenant
"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


# ── tenants ────────────────────────────────────────────────────────────────────

class Tenant(Base):
    __tablename__ = 'tenants'

    id           = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    firebase_uid = Column(Text, nullable=True, unique=True)  # Firebase Auth UID
    name         = Column(Text, nullable=False)
    gstin_enc    = Column(Text, nullable=True)   # AES-256-GCM encrypted
    pan_enc      = Column(Text, nullable=True)   # AES-256-GCM encrypted
    email_enc    = Column(Text, nullable=True)   # AES-256-GCM encrypted
    plan         = Column(String(20), nullable=False, default='starter')
    is_active    = Column(Boolean, nullable=False, default=True)
    created_at   = Column(DateTime(timezone=True), server_default=text('now()'))

    api_keys   = relationship('APIKey',        back_populates='tenant', cascade='all, delete-orphan')
    jobs       = relationship('AnalysisJob',   back_populates='tenant', cascade='all, delete-orphan')
    webhooks   = relationship('Webhook',       back_populates='tenant', cascade='all, delete-orphan')


# ── api_keys ───────────────────────────────────────────────────────────────────

class APIKey(Base):
    __tablename__ = 'api_keys'

    id         = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id  = Column(UUID(as_uuid=True), ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False)
    key_hash   = Column(Text, nullable=False, unique=True)  # SHA-256 hex, plaintext never stored
    label      = Column(Text, nullable=True)
    is_active  = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=text('now()'))
    expires_at = Column(DateTime(timezone=True), nullable=True)

    tenant = relationship('Tenant', back_populates='api_keys')


# ── analysis_jobs ──────────────────────────────────────────────────────────────

class AnalysisJob(Base):
    __tablename__ = 'analysis_jobs'

    id                 = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id          = Column(UUID(as_uuid=True), ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False)
    client_id          = Column(UUID(as_uuid=True), nullable=False)
    task_type          = Column(String(50), nullable=False)
    status             = Column(String(20), nullable=False, default='queued')
    idempotency_key    = Column(Text, nullable=True, unique=True)
    deduplicated       = Column(Boolean, nullable=False, default=False)
    file_references_enc = Column(Text, nullable=True)   # AES-256-GCM encrypted JSON
    notice_type        = Column(String(30), nullable=True)
    notice_reference   = Column(Text, nullable=True)
    notice_deadline    = Column(DateTime(timezone=True), nullable=True)
    notice_filed       = Column(Boolean, nullable=False, default=False)
    result_json_enc    = Column(Text, nullable=True)    # AES-256-GCM encrypted
    error_code         = Column(String(50), nullable=True)
    error_message      = Column(Text, nullable=True)
    celery_task_id     = Column(Text, nullable=True)
    created_at         = Column(DateTime(timezone=True), server_default=text('now()'))
    updated_at         = Column(DateTime(timezone=True), server_default=text('now()'), onupdate=datetime.utcnow)
    expires_at         = Column(DateTime(timezone=True), nullable=True)

    tenant = relationship('Tenant', back_populates='jobs')

    __table_args__ = (
        Index('idx_jobs_tenant_created', 'tenant_id', 'created_at'),
        Index(
            'idx_jobs_expires', 'expires_at',
            postgresql_where=text("status IN ('complete', 'failed')")
        ),
    )


# ── vendor_history ─────────────────────────────────────────────────────────────

class VendorHistory(Base):
    """Permanent per-period reconciliation history per vendor. Grows monthly."""
    __tablename__ = 'vendor_history'

    id              = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id       = Column(UUID(as_uuid=True), nullable=False)
    client_id       = Column(UUID(as_uuid=True), nullable=False)
    vendor_gstin    = Column(Text, nullable=False)
    vendor_name     = Column(Text, nullable=True)
    period          = Column(String(6), nullable=False)   # MMYYYY
    invoices_in_pr  = Column(Integer, nullable=True)
    invoices_in_2b  = Column(Integer, nullable=True)
    itc_at_risk_inr = Column(Numeric(15, 2), nullable=True)
    itc_matched_inr = Column(Numeric(15, 2), nullable=True)
    filed_on_time   = Column(Boolean, nullable=True)
    match_rate_pct  = Column(Numeric(5, 2), nullable=True)
    created_at      = Column(DateTime(timezone=True), server_default=text('now()'))

    __table_args__ = (
        Index('idx_vh_client_vendor', 'client_id', 'vendor_gstin', 'period'),
    )


# ── vendor_risk_scores ─────────────────────────────────────────────────────────

class VendorRiskScore(Base):
    """Pre-computed risk tier per vendor, updated by CDC trigger on vendor_history."""
    __tablename__ = 'vendor_risk_scores'

    tenant_id             = Column(UUID(as_uuid=True), primary_key=True)
    client_id             = Column(UUID(as_uuid=True), primary_key=True)
    vendor_gstin          = Column(Text, primary_key=True)
    risk_tier             = Column(String(10), nullable=False)    # HIGH | MEDIUM | LOW
    match_rate_pct        = Column(Numeric(5, 2), nullable=True)
    months_analysed       = Column(Integer, nullable=True)
    total_itc_at_risk_inr = Column(Numeric(15, 2), nullable=True)
    last_updated          = Column(DateTime(timezone=True), server_default=text('now()'))


# ── webhooks ───────────────────────────────────────────────────────────────────

class Webhook(Base):
    __tablename__ = 'webhooks'

    id          = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id   = Column(UUID(as_uuid=True), ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False)
    url         = Column(Text, nullable=False)
    secret_hash = Column(Text, nullable=False)   # SHA-256 of webhook secret
    events      = Column(ARRAY(Text), nullable=False)
    is_active   = Column(Boolean, nullable=False, default=True)
    created_at  = Column(DateTime(timezone=True), server_default=text('now()'))

    tenant = relationship('Tenant', back_populates='webhooks')
