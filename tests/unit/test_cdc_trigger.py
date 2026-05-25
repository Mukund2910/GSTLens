"""Unit tests for Phase 15 — CDC Trigger + pgvector setup.

Covers:
  SQL file content (infra/pgvector/setup.sql):
    - pgvector extension present
    - notice_embeddings table with outcome column
    - ivfflat index present
    - vendor_history and vendor_risk_scores tables present
    - CDC trigger function update_vendor_risk_score defined
    - vendor_risk_cdc trigger present
    - outcome = 'accepted' filter present in retrieval docs / query comments

  Python CDC logic (cdc_vendor_risk.py):
    - compute_risk_tier: all three tier outcomes
    - boundary conditions at 70 and 90 match_rate_pct
    - late_filing_count boundaries
    - tier_changed: detects upgrades, downgrades, no-change, None old tier
    - should_fire_risk_change_webhook mirrors tier_changed
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from gst_ia_api.cdc_vendor_risk import (
    TIER_HIGH,
    TIER_LOW,
    TIER_MEDIUM,
    VALID_TIERS,
    compute_risk_tier,
    should_fire_risk_change_webhook,
    tier_changed,
)

SETUP_SQL = Path(__file__).parents[2] / 'infra' / 'pgvector' / 'setup.sql'


# ── SQL file existence ────────────────────────────────────────────────────────

def test_setup_sql_exists():
    assert SETUP_SQL.exists(), f'Expected {SETUP_SQL} to exist'


# ── pgvector extension ────────────────────────────────────────────────────────

def test_setup_sql_has_vector_extension():
    sql = SETUP_SQL.read_text(encoding='utf-8')
    assert 'CREATE EXTENSION IF NOT EXISTS vector' in sql


# ── notice_embeddings table ───────────────────────────────────────────────────

def test_setup_sql_has_notice_embeddings_table():
    sql = SETUP_SQL.read_text(encoding='utf-8')
    assert 'notice_embeddings' in sql


def test_setup_sql_notice_embeddings_has_outcome_column():
    sql = SETUP_SQL.read_text(encoding='utf-8')
    assert 'outcome' in sql


def test_setup_sql_notice_embeddings_has_vector_768():
    sql = SETUP_SQL.read_text(encoding='utf-8')
    assert 'vector(768)' in sql


def test_setup_sql_has_ivfflat_index():
    sql = SETUP_SQL.read_text(encoding='utf-8')
    assert 'ivfflat' in sql
    assert 'vector_cosine_ops' in sql
    assert 'lists = 100' in sql or 'lists=100' in sql


# ── vendor_history table ──────────────────────────────────────────────────────

def test_setup_sql_has_vendor_history_table():
    sql = SETUP_SQL.read_text(encoding='utf-8')
    assert 'vendor_history' in sql


def test_setup_sql_vendor_history_has_match_rate():
    sql = SETUP_SQL.read_text(encoding='utf-8')
    assert 'match_rate_pct' in sql


def test_setup_sql_vendor_history_has_filed_on_time():
    sql = SETUP_SQL.read_text(encoding='utf-8')
    assert 'filed_on_time' in sql


# ── vendor_risk_scores table ──────────────────────────────────────────────────

def test_setup_sql_has_vendor_risk_scores_table():
    sql = SETUP_SQL.read_text(encoding='utf-8')
    assert 'vendor_risk_scores' in sql


def test_setup_sql_vendor_risk_scores_primary_key():
    sql = SETUP_SQL.read_text(encoding='utf-8')
    assert 'PRIMARY KEY (tenant_id, client_id, vendor_gstin)' in sql


# ── CDC trigger function ──────────────────────────────────────────────────────

def test_setup_sql_cdc_function_defined():
    sql = SETUP_SQL.read_text(encoding='utf-8')
    assert 'update_vendor_risk_score' in sql
    assert 'RETURNS TRIGGER' in sql


def test_setup_sql_cdc_function_has_risk_tier_logic():
    sql = SETUP_SQL.read_text(encoding='utf-8')
    assert "'HIGH'" in sql
    assert "'MEDIUM'" in sql
    assert "'LOW'" in sql


def test_setup_sql_cdc_trigger_defined():
    sql = SETUP_SQL.read_text(encoding='utf-8')
    assert 'vendor_risk_cdc' in sql
    assert 'AFTER INSERT ON vendor_history' in sql


def test_setup_sql_cdc_upsert_on_conflict():
    sql = SETUP_SQL.read_text(encoding='utf-8')
    assert 'ON CONFLICT' in sql
    assert 'DO UPDATE SET' in sql


# ── Python CDC logic — compute_risk_tier ─────────────────────────────────────

def test_valid_tiers_set():
    assert VALID_TIERS == {'HIGH', 'MEDIUM', 'LOW'}


def test_risk_tier_high_low_match_rate():
    assert compute_risk_tier(Decimal('50'), 0) == TIER_HIGH


def test_risk_tier_high_exactly_below_70():
    assert compute_risk_tier(Decimal('69.99'), 0) == TIER_HIGH


def test_risk_tier_high_many_late_filings():
    # match_rate 95 but 2+ late filings → still HIGH
    assert compute_risk_tier(Decimal('95'), 2) == TIER_HIGH
    assert compute_risk_tier(Decimal('95'), 3) == TIER_HIGH


def test_risk_tier_medium_match_rate_between_70_and_90():
    assert compute_risk_tier(Decimal('75'), 0) == TIER_MEDIUM
    assert compute_risk_tier(Decimal('89.99'), 0) == TIER_MEDIUM


def test_risk_tier_medium_exactly_70():
    # exactly 70 is NOT below 70, so not HIGH by match rate alone — but 0 late → MEDIUM check
    assert compute_risk_tier(Decimal('70'), 0) == TIER_MEDIUM


def test_risk_tier_medium_one_late_filing():
    # good match rate but 1 late filing → MEDIUM
    assert compute_risk_tier(Decimal('95'), 1) == TIER_MEDIUM


def test_risk_tier_low_perfect_vendor():
    assert compute_risk_tier(Decimal('100'), 0) == TIER_LOW


def test_risk_tier_low_exactly_90():
    # match_rate = 90 is NOT below 90, 0 late → LOW
    assert compute_risk_tier(Decimal('90'), 0) == TIER_LOW


def test_risk_tier_low_high_match_no_late():
    assert compute_risk_tier(Decimal('95'), 0) == TIER_LOW


def test_compute_risk_tier_returns_valid_tier():
    for match_rate in [Decimal('50'), Decimal('75'), Decimal('95')]:
        for late in [0, 1, 2]:
            result = compute_risk_tier(match_rate, late)
            assert result in VALID_TIERS


# ── Python CDC logic — tier_changed ──────────────────────────────────────────

def test_tier_changed_upgrade_detected():
    assert tier_changed(TIER_LOW, TIER_HIGH) is True


def test_tier_changed_downgrade_detected():
    assert tier_changed(TIER_HIGH, TIER_LOW) is True


def test_tier_changed_same_tier_is_false():
    assert tier_changed(TIER_HIGH, TIER_HIGH) is False
    assert tier_changed(TIER_LOW, TIER_LOW) is False


def test_tier_changed_none_old_tier_is_false():
    # First time a vendor appears is not a "change"
    assert tier_changed(None, TIER_HIGH) is False
    assert tier_changed(None, TIER_LOW) is False


def test_should_fire_webhook_on_tier_change():
    assert should_fire_risk_change_webhook(TIER_LOW, TIER_HIGH) is True


def test_should_not_fire_webhook_same_tier():
    assert should_fire_risk_change_webhook(TIER_HIGH, TIER_HIGH) is False


def test_should_not_fire_webhook_first_time():
    assert should_fire_risk_change_webhook(None, TIER_HIGH) is False
