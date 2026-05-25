"""Integration tests for Phase 15 — pgvector notice embeddings.

Tests NullVectorStore and PgVectorStore using a mock psycopg2 connection.
Verifies:
  - Protocol compliance for both implementations
  - NullVectorStore: upsert is no-op, find returns empty list
  - PgVectorStore: upsert executes correct INSERT SQL with outcome column
  - PgVectorStore: find_similar_notices filters by outcome='accepted'
  - PgVectorStore: find_similar_notices filters by notice_type
  - PgVectorStore: find_similar_notices applies min_similarity threshold
  - PgVectorStore: find_similar_notices respects top_k
  - PgVectorStore: result shape is list[dict] with notice_id, metadata, similarity
"""
from __future__ import annotations

import json
from unittest.mock import MagicMock, call

import pytest

from gst_ia_api.vector_store import NullVectorStore, PgVectorStore, VectorStore


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_embedding(dim: int = 768, value: float = 0.1) -> list[float]:
    return [value] * dim


def _make_mock_conn(fetchall_return: list | None = None) -> MagicMock:
    """Create a mock psycopg2 connection with a cursor that returns fetchall_return."""
    conn = MagicMock()
    cursor = MagicMock()
    cursor.__enter__ = MagicMock(return_value=cursor)
    cursor.__exit__ = MagicMock(return_value=False)
    cursor.fetchall.return_value = fetchall_return or []
    conn.cursor.return_value = cursor
    return conn


# ── Protocol compliance ───────────────────────────────────────────────────────

def test_null_vector_store_satisfies_protocol():
    store = NullVectorStore()
    assert isinstance(store, VectorStore)


def test_pg_vector_store_satisfies_protocol():
    conn = _make_mock_conn()
    store = PgVectorStore(conn)
    assert isinstance(store, VectorStore)


# ── NullVectorStore ───────────────────────────────────────────────────────────

def test_null_upsert_is_noop():
    store = NullVectorStore()
    store.upsert_notice_embedding('id1', 'ASMT-10', _make_embedding(), {'k': 'v'})
    store.upsert_notice_embedding('id2', 'DRC-01', _make_embedding(), {}, outcome='accepted')
    # No exception — just silently discarded


def test_null_find_returns_empty_list():
    store = NullVectorStore()
    result = store.find_similar_notices(_make_embedding(), 'ASMT-10')
    assert result == []


def test_null_find_returns_empty_with_various_top_k():
    store = NullVectorStore()
    for k in [1, 3, 10]:
        assert store.find_similar_notices(_make_embedding(), 'DRC-01', top_k=k) == []


# ── PgVectorStore — upsert ────────────────────────────────────────────────────

def test_pg_upsert_executes_insert_sql():
    conn = _make_mock_conn()
    store = PgVectorStore(conn)
    store.upsert_notice_embedding('notice-1', 'ASMT-10', _make_embedding(3), {'a': 1})
    cursor = conn.cursor.return_value.__enter__.return_value
    assert cursor.execute.called
    sql, params = cursor.execute.call_args[0]
    assert 'INSERT INTO notice_embeddings' in sql
    assert params[0] == 'notice-1'
    assert params[1] == 'ASMT-10'


def test_pg_upsert_includes_outcome_param():
    conn = _make_mock_conn()
    store = PgVectorStore(conn)
    store.upsert_notice_embedding(
        'notice-2', 'DRC-01', _make_embedding(3), {'b': 2}, outcome='accepted'
    )
    cursor = conn.cursor.return_value.__enter__.return_value
    _, params = cursor.execute.call_args[0]
    assert params[-1] == 'accepted'


def test_pg_upsert_default_outcome_is_pending():
    conn = _make_mock_conn()
    store = PgVectorStore(conn)
    store.upsert_notice_embedding('notice-3', 'DRC-01', _make_embedding(3), {})
    cursor = conn.cursor.return_value.__enter__.return_value
    _, params = cursor.execute.call_args[0]
    assert params[-1] == 'pending'


def test_pg_upsert_calls_commit():
    conn = _make_mock_conn()
    store = PgVectorStore(conn)
    store.upsert_notice_embedding('id-x', 'ASMT-10', _make_embedding(3), {})
    conn.commit.assert_called_once()


def test_pg_upsert_serialises_embedding_as_vector_literal():
    conn = _make_mock_conn()
    store = PgVectorStore(conn)
    embedding = [0.1, 0.2, 0.3]
    store.upsert_notice_embedding('id-y', 'ASMT-10', embedding, {})
    cursor = conn.cursor.return_value.__enter__.return_value
    _, params = cursor.execute.call_args[0]
    vec_param = params[2]
    assert vec_param == '[0.1,0.2,0.3]'


# ── PgVectorStore — find_similar_notices ─────────────────────────────────────

def _make_db_row(notice_id: str = 'n1', metadata: dict | None = None,
                 similarity: float = 0.95):
    return (notice_id, metadata or {'drafted': 'response text'}, similarity)


def test_pg_find_executes_select_sql():
    conn = _make_mock_conn(fetchall_return=[])
    store = PgVectorStore(conn)
    store.find_similar_notices(_make_embedding(3), 'ASMT-10')
    cursor = conn.cursor.return_value.__enter__.return_value
    assert cursor.execute.called
    sql, _ = cursor.execute.call_args[0]
    assert 'SELECT' in sql
    assert 'notice_embeddings' in sql


def test_pg_find_filters_by_accepted_outcome():
    conn = _make_mock_conn(fetchall_return=[])
    store = PgVectorStore(conn)
    store.find_similar_notices(_make_embedding(3), 'ASMT-10')
    cursor = conn.cursor.return_value.__enter__.return_value
    sql, _ = cursor.execute.call_args[0]
    assert "outcome = 'accepted'" in sql


def test_pg_find_filters_by_notice_type():
    conn = _make_mock_conn(fetchall_return=[])
    store = PgVectorStore(conn)
    store.find_similar_notices(_make_embedding(3), 'DRC-01')
    cursor = conn.cursor.return_value.__enter__.return_value
    _, params = cursor.execute.call_args[0]
    assert 'DRC-01' in params


def test_pg_find_passes_min_similarity_threshold():
    conn = _make_mock_conn(fetchall_return=[])
    store = PgVectorStore(conn)
    store.find_similar_notices(_make_embedding(3), 'DRC-01', min_similarity=0.85)
    cursor = conn.cursor.return_value.__enter__.return_value
    _, params = cursor.execute.call_args[0]
    assert 0.85 in params


def test_pg_find_passes_top_k():
    conn = _make_mock_conn(fetchall_return=[])
    store = PgVectorStore(conn)
    store.find_similar_notices(_make_embedding(3), 'ASMT-10', top_k=5)
    cursor = conn.cursor.return_value.__enter__.return_value
    _, params = cursor.execute.call_args[0]
    assert 5 in params


def test_pg_find_returns_list_of_dicts():
    rows = [_make_db_row('n1', similarity=0.92), _make_db_row('n2', similarity=0.88)]
    conn = _make_mock_conn(fetchall_return=rows)
    store = PgVectorStore(conn)
    result = store.find_similar_notices(_make_embedding(3), 'ASMT-10')
    assert isinstance(result, list)
    assert len(result) == 2
    for item in result:
        assert 'notice_id' in item
        assert 'metadata' in item
        assert 'similarity' in item


def test_pg_find_similarity_is_float():
    rows = [_make_db_row('n1', similarity=0.92)]
    conn = _make_mock_conn(fetchall_return=rows)
    store = PgVectorStore(conn)
    result = store.find_similar_notices(_make_embedding(3), 'ASMT-10')
    assert isinstance(result[0]['similarity'], float)


def test_pg_find_empty_db_returns_empty_list():
    conn = _make_mock_conn(fetchall_return=[])
    store = PgVectorStore(conn)
    result = store.find_similar_notices(_make_embedding(3), 'DRC-01')
    assert result == []


def test_pg_find_min_similarity_08_is_default():
    conn = _make_mock_conn(fetchall_return=[])
    store = PgVectorStore(conn)
    store.find_similar_notices(_make_embedding(3), 'ASMT-10')
    cursor = conn.cursor.return_value.__enter__.return_value
    _, params = cursor.execute.call_args[0]
    assert 0.8 in params
