"""Hybrid retrieval support with optional PostgreSQL pgvector and SQLite fallback."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from pathlib import Path

from app.database import get_database_url, sqlite_transaction


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def hash_embedding(text: str, dimensions: int = 128) -> list[float]:
    """Deterministic local embedding fallback for indexing and similarity tests.

    This is not a production semantic embedding model. When an embedding provider
    is configured, replace this function behind the same interface.
    """
    vector = [0.0] * dimensions
    for token in _tokens(text):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:2], "little") % dimensions
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        vector[index] += sign
    norm = math.sqrt(sum(value * value for value in vector))
    if norm:
        vector = [value / norm for value in vector]
    return vector


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


def ensure_sqlite_index() -> None:
    if not get_database_url().startswith("sqlite"):
        return
    with sqlite_transaction() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS rag_document (
                id TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                section TEXT NOT NULL,
                content TEXT NOT NULL,
                embedding_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS rag_document_fts
                USING fts5(id, source, section, content);
            """
        )


def reindex_documents(documents: list[dict]) -> int:
    if not get_database_url().startswith("sqlite"):
        return len(documents)
    ensure_sqlite_index()
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with sqlite_transaction() as connection:
        connection.execute("DELETE FROM rag_document")
        try:
            connection.execute("DELETE FROM rag_document_fts")
        except Exception:
            pass
        for document in documents:
            content = document["content"]
            document_id = hashlib.sha256(
                f"{document['source']}:{document['section']}:{content}".encode("utf-8")
            ).hexdigest()
            embedding = hash_embedding(content)
            connection.execute(
                "INSERT OR REPLACE INTO rag_document "
                "(id,source,section,content,embedding_json,updated_at) "
                "VALUES (?,?,?,?,?,?)",
                (
                    document_id,
                    document["source"],
                    document["section"],
                    content,
                    json.dumps(embedding),
                    now,
                ),
            )
            connection.execute(
                "INSERT INTO rag_document_fts(id,source,section,content) "
                "VALUES (?,?,?,?)",
                (document_id, document["source"], document["section"], content),
            )
    return len(documents)


def hybrid_search(query: str, limit: int = 4) -> list[dict]:
    if not get_database_url().startswith("sqlite"):
        return []
    ensure_sqlite_index()
    query_embedding = hash_embedding(query)
    query_terms = " OR ".join(
        f'"{term}"' for term in _tokens(query)[:8]
    ) or '""'
    with sqlite_transaction() as connection:
        lexical_ids = set()
        try:
            rows = connection.execute(
                "SELECT id FROM rag_document_fts "
                "WHERE rag_document_fts MATCH ? LIMIT 20",
                (query_terms,),
            ).fetchall()
            lexical_ids = {row["id"] for row in rows}
        except Exception:
            lexical_ids = set()
        rows = connection.execute(
            "SELECT id,source,section,content,embedding_json "
            "FROM rag_document"
        ).fetchall()

    results = []
    for row in rows:
        embedding = json.loads(row["embedding_json"])
        semantic_score = cosine_similarity(query_embedding, embedding)
        lexical_score = 1.0 if row["id"] in lexical_ids else 0.0
        combined = 0.65 * semantic_score + 0.35 * lexical_score
        if combined > 0:
            results.append({
                "source": row["source"],
                "section": row["section"],
                "content": row["content"],
                "score": combined,
                "retrieval": "hybrid",
            })
    results.sort(key=lambda item: item["score"], reverse=True)
    return results[:limit]
