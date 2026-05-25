from __future__ import annotations

from typing import Any, Optional, Protocol, runtime_checkable

from gst_ia_api.metrics import vector_queries_total


# ── Protocol: the vector store interface (concrete impl uses asyncpg + pgvector) ─

@runtime_checkable
class VectorStore(Protocol):
    def upsert_notice_embedding(
        self,
        notice_id: str,
        notice_type: str,
        embedding: list[float],
        metadata: dict,
        *,
        outcome: str = 'pending',
    ) -> None: ...

    def find_similar_notices(
        self,
        embedding: list[float],
        notice_type: str,
        top_k: int = 3,
        min_similarity: float = 0.8,
    ) -> list[dict]:
        """Return the top-k similar notices with outcome='accepted' only."""
        ...


# ── Null implementation (used in tests and when vector DB unavailable) ────────

class NullVectorStore:
    """No-op vector store — returns empty results, silently discards upserts."""

    def upsert_notice_embedding(
        self,
        notice_id: str,
        notice_type: str,
        embedding: list[float],
        metadata: dict,
        *,
        outcome: str = 'pending',
    ) -> None:
        pass

    def find_similar_notices(
        self,
        embedding: list[float],
        notice_type: str,
        top_k: int = 3,
        min_similarity: float = 0.8,
    ) -> list[dict]:
        return []


# ── PostgreSQL + pgvector implementation ─────────────────────────────────────

class PgVectorStore:
    """Synchronous wrapper around a psycopg2 connection for pgvector operations.

    Table schema (created by infra/pgvector/setup.sql — simplified form used here):
        CREATE TABLE notice_embeddings (
            id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            notice_id   TEXT UNIQUE NOT NULL,
            notice_type TEXT NOT NULL,
            embedding   vector(768) NOT NULL,
            metadata    JSONB NOT NULL DEFAULT '{}',
            outcome     TEXT NOT NULL DEFAULT 'pending',
            created_at  TIMESTAMPTZ DEFAULT now()
        );
        CREATE INDEX idx_notice_emb ON notice_embeddings
            USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

    find_similar_notices() filters outcome = 'accepted' — only proven
    responses are used as few-shot examples in the Drafter prompt.
    """

    def __init__(self, connection: Any) -> None:
        self._conn = connection

    def upsert_notice_embedding(
        self,
        notice_id: str,
        notice_type: str,
        embedding: list[float],
        metadata: dict,
        *,
        outcome: str = 'pending',
    ) -> None:
        import json as _json
        vec = '[' + ','.join(str(x) for x in embedding) + ']'
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO notice_embeddings
                    (notice_id, notice_type, embedding, metadata, outcome)
                VALUES (%s, %s, %s::vector, %s, %s)
                ON CONFLICT (notice_id) DO UPDATE
                  SET embedding   = EXCLUDED.embedding,
                      metadata    = EXCLUDED.metadata,
                      outcome     = EXCLUDED.outcome
                """,
                (notice_id, notice_type, vec, _json.dumps(metadata), outcome),
            )
        self._conn.commit()

    def find_similar_notices(
        self,
        embedding: list[float],
        notice_type: str,
        top_k: int = 3,
        min_similarity: float = 0.8,
    ) -> list[dict]:
        """Return top-k similar notices that were accepted (outcome = 'accepted').

        Only accepted drafts are returned so the Drafter prompt is seeded with
        proven responses, not rejected or pending ones.
        """
        import json as _json
        vec = '[' + ','.join(str(x) for x in embedding) + ']'
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT notice_id, metadata,
                       1 - (embedding <=> %s::vector) AS similarity
                FROM notice_embeddings
                WHERE notice_type = %s
                  AND outcome = 'accepted'
                  AND 1 - (embedding <=> %s::vector) >= %s
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (vec, notice_type, vec, min_similarity, vec, top_k),
            )
            rows = cur.fetchall()
        vector_queries_total.labels(notice_type=notice_type).inc()
        return [
            {'notice_id': r[0], 'metadata': r[1], 'similarity': float(r[2])}
            for r in rows
        ]
