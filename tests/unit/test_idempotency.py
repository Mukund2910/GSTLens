"""Unit tests for idempotency module (Phase 12).

Three required scenarios:
  1. Same files → same idempotency key → same job_id returned
  2. Second submission within 24h → deduplicated=True, existing job_id returned
  3. After 24h (key expired) → new job created, deduplicated=False
"""
from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any, Optional

import pytest

from gst_ia_api.idempotency import (
    IdempotencyResult,
    _TTL_SECONDS,
    check_idempotency,
    generate_idempotency_key,
)


# ── FakeRedis ─────────────────────────────────────────────────────────────────

class FakeRedis:
    """Minimal Redis double with optional TTL expiry control."""

    def __init__(self) -> None:
        self._store: dict[str, str] = {}
        self._expired: set[str] = set()

    def get(self, key: str) -> Optional[bytes]:
        if key in self._expired:
            return None
        val = self._store.get(key)
        return val.encode() if val is not None else None

    def setex(self, key: str, ttl: int, value: str) -> None:
        self._store[key] = value

    def expire(self, key: str) -> None:
        """Test helper: simulate TTL expiry for a key."""
        self._expired.add(key)


# ── Scenario 1: same files → same key ────────────────────────────────────────

class TestGenerateIdempotencyKey:
    def test_same_inputs_produce_same_key(self, tmp_path):
        f1 = tmp_path / 'gstr2b.json'
        f2 = tmp_path / 'pr.csv'
        f1.write_bytes(b'{"data": 1}')
        f2.write_bytes(b'vendor,amount\nalpha,100')

        key1 = generate_idempotency_key('T1', 'C1', '032024', f1, f2)
        key2 = generate_idempotency_key('T1', 'C1', '032024', f1, f2)

        assert key1 == key2

    def test_different_tenant_produces_different_key(self, tmp_path):
        f1 = tmp_path / 'gstr2b.json'
        f1.write_bytes(b'{}')

        key1 = generate_idempotency_key('TENANT_A', 'C1', '032024', f1, None)
        key2 = generate_idempotency_key('TENANT_B', 'C1', '032024', f1, None)

        assert key1 != key2

    def test_different_period_produces_different_key(self, tmp_path):
        f1 = tmp_path / 'gstr2b.json'
        f1.write_bytes(b'{}')

        key1 = generate_idempotency_key('T1', 'C1', '032024', f1, None)
        key2 = generate_idempotency_key('T1', 'C1', '042024', f1, None)

        assert key1 != key2

    def test_different_file_content_produces_different_key(self, tmp_path):
        f1 = tmp_path / 'gstr2b_v1.json'
        f2 = tmp_path / 'gstr2b_v2.json'
        f1.write_bytes(b'{"version": 1}')
        f2.write_bytes(b'{"version": 2}')

        key1 = generate_idempotency_key('T1', 'C1', '032024', f1, None)
        key2 = generate_idempotency_key('T1', 'C1', '032024', f2, None)

        assert key1 != key2

    def test_absent_path_treated_as_empty_hash(self, tmp_path):
        f1 = tmp_path / 'gstr2b.json'
        f1.write_bytes(b'{}')

        key_no_pr = generate_idempotency_key('T1', 'C1', '032024', f1, None)
        key_also_no_pr = generate_idempotency_key('T1', 'C1', '032024', f1, None)

        assert key_no_pr == key_also_no_pr

    def test_key_is_64_char_hex_string(self, tmp_path):
        f1 = tmp_path / 'gstr2b.json'
        f1.write_bytes(b'{}')

        key = generate_idempotency_key('T1', 'C1', '032024', f1, None)

        assert len(key) == 64
        assert all(c in '0123456789abcdef' for c in key)


# ── Scenario 2: second submission → deduplicated=True ─────────────────────────

class TestCheckIdempotencyDeduplication:
    def test_first_submission_not_deduplicated(self):
        redis = FakeRedis()
        job_id = str(uuid.uuid4())
        key = 'abc123'

        result = check_idempotency(redis, key, job_id)

        assert result.deduplicated is False
        assert result.job_id == job_id

    def test_second_submission_is_deduplicated(self):
        """Scenario 2: same idempotency key within 24h → returns existing job."""
        redis = FakeRedis()
        original_job = 'job-original-001'
        duplicate_job = 'job-duplicate-002'
        key = 'same-key-xyz'

        # First submission — stores original_job
        r1 = check_idempotency(redis, key, original_job)
        # Second submission — should return original_job, deduplicated=True
        r2 = check_idempotency(redis, key, duplicate_job)

        assert r1.deduplicated is False
        assert r1.job_id == original_job
        assert r2.deduplicated is True
        assert r2.job_id == original_job  # original, not the new one

    def test_deduplicated_job_id_matches_original(self):
        redis = FakeRedis()
        original = 'job-aabbcc'
        key = 'unique-key-99'

        check_idempotency(redis, key, original)
        result = check_idempotency(redis, key, 'job-new-999')

        assert result.job_id == original

    def test_different_keys_are_independent(self):
        redis = FakeRedis()
        job_a = 'job-aaa'
        job_b = 'job-bbb'

        r_a = check_idempotency(redis, 'key-a', job_a)
        r_b = check_idempotency(redis, 'key-b', job_b)

        assert r_a.deduplicated is False
        assert r_b.deduplicated is False
        assert r_a.job_id == job_a
        assert r_b.job_id == job_b

    def test_redis_key_uses_idempotency_prefix(self):
        redis = FakeRedis()
        key = 'mykey123'

        check_idempotency(redis, key, 'job-x')

        assert f'idempotency:{key}' in redis._store

    def test_stored_value_contains_job_id(self):
        redis = FakeRedis()
        job_id = 'job-stored-check'
        key = 'stored-key'

        check_idempotency(redis, key, job_id)

        raw = redis._store[f'idempotency:{key}']
        payload = json.loads(raw)
        assert payload['job_id'] == job_id

    def test_ttl_is_24_hours(self):
        """The setex call must use _TTL_SECONDS (86400)."""
        calls: list[tuple] = []

        class RecordingRedis(FakeRedis):
            def setex(self, key, ttl, value):
                calls.append((key, ttl, value))
                super().setex(key, ttl, value)

        redis = RecordingRedis()
        check_idempotency(redis, 'ttl-test', 'job-ttl')

        assert len(calls) == 1
        assert calls[0][1] == _TTL_SECONDS  # must be 86400


# ── Scenario 3: after 24h → new job created ───────────────────────────────────

class TestCheckIdempotencyExpiry:
    def test_after_24h_expired_key_creates_new_job(self):
        """Scenario 3: after TTL expires, same key → new job, deduplicated=False."""
        redis = FakeRedis()
        key = 'expiry-test-key'
        original_job = 'job-original'
        new_job = 'job-after-expiry'

        # First submission
        r1 = check_idempotency(redis, key, original_job)
        assert r1.deduplicated is False

        # Simulate 24h passing — key expires from Redis
        redis.expire(f'idempotency:{key}')

        # Re-submission after expiry → treated as fresh
        r2 = check_idempotency(redis, key, new_job)

        assert r2.deduplicated is False
        assert r2.job_id == new_job

    def test_expired_then_resubmit_stores_new_job(self):
        redis = FakeRedis()
        key = 'expiry-store-key'

        check_idempotency(redis, key, 'job-old')
        redis.expire(f'idempotency:{key}')
        check_idempotency(redis, key, 'job-new')

        # The new job_id should now be persisted
        raw = redis._store[f'idempotency:{key}']
        assert json.loads(raw)['job_id'] == 'job-new'

    def test_within_window_still_deduplicates_after_expire_reset(self):
        """Within-window deduplication still works after a different key expires."""
        redis = FakeRedis()

        # Two separate keys
        check_idempotency(redis, 'key-live', 'job-live')
        check_idempotency(redis, 'key-dead', 'job-dead')

        # Only expire 'key-dead'
        redis.expire('idempotency:key-dead')

        # 'key-live' should still deduplicate
        r = check_idempotency(redis, 'key-live', 'job-new')
        assert r.deduplicated is True
        assert r.job_id == 'job-live'


# ── End-to-end scenario: full flow with real files ────────────────────────────

class TestIdempotencyEndToEnd:
    def test_same_files_same_period_deduplicate(self, tmp_path):
        """Full scenario: generate key from files → check → check again."""
        gstr2b = tmp_path / 'gstr2b.json'
        pr = tmp_path / 'pr.csv'
        gstr2b.write_bytes(b'{"gstin": "29AAAAC0000A1ZW", "b2b": []}')
        pr.write_bytes(b'vendor_gstin,invoice_number\n29AAAAC0000A1ZW,INV001')

        redis = FakeRedis()
        job1 = 'job-e2e-001'
        job2 = 'job-e2e-002'

        key = generate_idempotency_key('T1', 'C1', '032024', gstr2b, pr)

        r1 = check_idempotency(redis, key, job1)
        r2 = check_idempotency(redis, key, job2)

        assert r1.deduplicated is False
        assert r1.job_id == job1
        assert r2.deduplicated is True
        assert r2.job_id == job1

    def test_modified_file_creates_new_job(self, tmp_path):
        """Changing file content changes the key → new job, not deduplicated."""
        gstr2b_v1 = tmp_path / 'gstr2b_v1.json'
        gstr2b_v2 = tmp_path / 'gstr2b_v2.json'
        gstr2b_v1.write_bytes(b'{"version": 1}')
        gstr2b_v2.write_bytes(b'{"version": 2}')

        redis = FakeRedis()
        job1 = 'job-v1'
        job2 = 'job-v2'

        key1 = generate_idempotency_key('T1', 'C1', '032024', gstr2b_v1, None)
        key2 = generate_idempotency_key('T1', 'C1', '032024', gstr2b_v2, None)

        r1 = check_idempotency(redis, key1, job1)
        r2 = check_idempotency(redis, key2, job2)

        assert r1.deduplicated is False
        assert r2.deduplicated is False
        assert r1.job_id == job1
        assert r2.job_id == job2
