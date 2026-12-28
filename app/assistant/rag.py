"""Lightweight lexical RAG over local GeoInsight documentation."""

from __future__ import annotations

import re
from pathlib import Path

from app.config import BASE_DIR


def _documents() -> list[dict]:
    names = ("MODULE1.md", "MODULE2.md", "MODULE3.md", "data/README.md", "API.md")
    documents = []
    for name in names:
        path = BASE_DIR / name
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        section = ""
        for block in re.split(r"\n(?=#{1,3} )", text):
            if block.startswith("#"):
                heading = re.search(r"^#{1,3}\s+(.+)$", block, re.M)
                section = heading.group(1) if heading else name
            elif block.strip():
                section = name
            content = block.strip()
            if content:
                documents.append({
                    "source": name,
                    "section": section,
                    "content": content[:4000],
                })
    return documents


def _chunk_text(text: str, source: str, chunk_words: int = 220) -> list[dict]:
    words = text.split()
    chunks = []
    for offset in range(0, len(words), chunk_words):
        chunk = " ".join(words[offset:offset + chunk_words])
        chunks.append({
            "source": source,
            "section": f"chunk-{offset // chunk_words + 1}",
            "content": chunk,
        })
    return chunks


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def retrieve(query: str, limit: int = 4) -> list[dict]:
    from app.assistant.vector_store import hybrid_search, reindex_documents

    documents = _documents()
    chunks = []
    for document in documents:
        chunks.extend(
            _chunk_text(document["content"], document["source"])
        )
    reindex_documents(chunks)
    hybrid = hybrid_search(query, limit=limit)
    if hybrid:
        return hybrid
    query_tokens = _tokens(query)
    if not query_tokens:
        return []
    results = []
    for document in _documents():
        document_tokens = _tokens(document["content"] + " " + document["section"])
        overlap = len(query_tokens & document_tokens)
        if overlap:
            results.append({
                **document,
                "score": overlap / max(len(query_tokens), 1),
            })
    results.sort(key=lambda item: item["score"], reverse=True)
    return results[:limit]
