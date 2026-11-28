"""Chunk storage and hybrid retrieval (vector similarity + Postgres full-text search).

Results from both retrievers are fused with Reciprocal Rank Fusion (RRF), which needs no
score calibration between the two and is robust when one side returns nothing.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.embeddings import get_embedder

_backend_cache: dict[str, str] = {}
# Bind vectors as text, then cast, so asyncpg needs no pgvector-specific codec.
_VEC = "CAST(CAST(:q AS text) AS vector)"
_ARR = "CAST(CAST(:q AS text) AS real[])"
_WORD_RE = re.compile(r"[A-Za-z0-9]+")
RRF_K = 60


@dataclass
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    title: str
    content: str
    score: float
    vector_rank: int | None = None
    keyword_rank: int | None = None


async def vector_backend(session: AsyncSession) -> str:
    """Return 'pgvector' or 'array' depending on how the embedding column was created."""
    if "backend" not in _backend_cache:
        column_type = (
            await session.execute(
                text(
                    "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
                    "WHERE attrelid = 'document_chunks'::regclass AND attname = 'embedding'"
                )
            )
        ).scalar_one()
        _backend_cache["backend"] = "pgvector" if column_type.startswith("vector") else "array"
    return _backend_cache["backend"]


def _literal(vector: list[float], backend: str) -> str:
    body = ",".join(f"{v:.7f}" for v in vector)
    return f"[{body}]" if backend == "pgvector" else "{" + body + "}"


async def add_chunks(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    document_id: uuid.UUID,
    chunks: list[str],
    embeddings: list[list[float]],
) -> None:
    backend = await vector_backend(session)
    cast = "vector" if backend == "pgvector" else "real[]"
    stmt = text(
        "INSERT INTO document_chunks (id, tenant_id, document_id, chunk_index, content, embedding) "
        "VALUES (:id, :tenant_id, :document_id, :chunk_index, :content, "
        f"CAST(CAST(:embedding AS text) AS {cast}))"
    )
    for index, (chunk, vector) in enumerate(zip(chunks, embeddings, strict=True)):
        await session.execute(
            stmt,
            {
                "id": uuid.uuid4(),
                "tenant_id": tenant_id,
                "document_id": document_id,
                "chunk_index": index,
                "content": chunk,
                "embedding": _literal(vector, backend),
            },
        )


def _or_tsquery(query: str) -> str | None:
    words = [w.lower() for w in _WORD_RE.findall(query) if len(w) > 1]
    if not words:
        return None
    return " | ".join(dict.fromkeys(words))


async def _vector_search(
    session: AsyncSession, tenant_id: uuid.UUID, query_vector: list[float], limit: int
) -> list[tuple[uuid.UUID, float]]:
    backend = await vector_backend(session)
    literal = _literal(query_vector, backend)
    if backend == "pgvector":
        sql = (
            f"SELECT id, 1 - (embedding <=> {_VEC}) AS score FROM document_chunks "
            f"WHERE tenant_id = :tenant_id ORDER BY embedding <=> {_VEC} LIMIT :limit"
        )
    else:
        sql = (
            f"SELECT id, supportops_dot(embedding, {_ARR}) AS score "
            "FROM document_chunks WHERE tenant_id = :tenant_id ORDER BY score DESC LIMIT :limit"
        )
    rows = await session.execute(text(sql), {"q": literal, "tenant_id": tenant_id, "limit": limit})
    return [(row.id, float(row.score or 0.0)) for row in rows]


async def _keyword_search(
    session: AsyncSession, tenant_id: uuid.UUID, query: str, limit: int
) -> list[tuple[uuid.UUID, float]]:
    tsquery = _or_tsquery(query)
    if not tsquery:
        return []
    rows = await session.execute(
        text(
            "SELECT id, ts_rank_cd(search, to_tsquery('english', :q)) AS score "
            "FROM document_chunks WHERE tenant_id = :tenant_id "
            "AND search @@ to_tsquery('english', :q) ORDER BY score DESC LIMIT :limit"
        ),
        {"q": tsquery, "tenant_id": tenant_id, "limit": limit},
    )
    return [(row.id, float(row.score)) for row in rows]


async def hybrid_search(
    session: AsyncSession, tenant_id: uuid.UUID, query: str, k: int = 4
) -> list[RetrievedChunk]:
    query_vector = await get_embedder().embed_query(query)
    candidates = max(k * 4, 12)
    # An all-zero query vector (no usable tokens) has no direction; skip the vector half.
    vector_hits = (
        await _vector_search(session, tenant_id, query_vector, candidates)
        if any(query_vector)
        else []
    )
    keyword_hits = await _keyword_search(session, tenant_id, query, candidates)

    fused: dict[uuid.UUID, float] = {}
    vector_rank: dict[uuid.UUID, int] = {}
    keyword_rank: dict[uuid.UUID, int] = {}
    for rank, (chunk_id, _) in enumerate(vector_hits, start=1):
        fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (RRF_K + rank)
        vector_rank[chunk_id] = rank
    for rank, (chunk_id, _) in enumerate(keyword_hits, start=1):
        fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (RRF_K + rank)
        keyword_rank[chunk_id] = rank

    top_ids = sorted(fused, key=lambda cid: fused[cid], reverse=True)[:k]
    if not top_ids:
        return []
    rows = await session.execute(
        text(
            "SELECT c.id, c.document_id, c.content, d.title FROM document_chunks c "
            "JOIN documents d ON d.id = c.document_id "
            "WHERE c.tenant_id = :tenant_id AND c.id = ANY(:ids)"
        ),
        {"tenant_id": tenant_id, "ids": top_ids},
    )
    by_id = {row.id: row for row in rows}
    return [
        RetrievedChunk(
            chunk_id=cid,
            document_id=by_id[cid].document_id,
            title=by_id[cid].title,
            content=by_id[cid].content,
            score=round(fused[cid], 5),
            vector_rank=vector_rank.get(cid),
            keyword_rank=keyword_rank.get(cid),
        )
        for cid in top_ids
        if cid in by_id
    ]
