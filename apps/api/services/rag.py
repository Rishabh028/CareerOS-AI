from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Sequence

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import ProfileChunk
from services.llm import cosine_similarity, llm_gateway


@dataclass
class RetrievedChunk:
    chunk: ProfileChunk
    vector_score: float
    keyword_score: float
    hybrid_score: float


def _tokenize(text_value: str) -> set[str]:
    return set(re.findall(r"[a-z0-9+#.]{2,}", (text_value or "").lower()))


def _keyword_overlap_score(query_tokens: set[str], doc_text: str) -> float:
    if not query_tokens:
        return 0.0
    doc_tokens = _tokenize(doc_text)
    if not doc_tokens:
        return 0.0
    hits = len(query_tokens.intersection(doc_tokens))
    return min(1.0, hits / max(1, min(len(query_tokens), 12)))


async def hybrid_search_profile_chunks(
    session: AsyncSession,
    profile_id: str,
    query_text: str,
    top_k: int = 8,
    chunk_types: Optional[Sequence[str]] = None,
) -> List[RetrievedChunk]:
    """
    Performs hybrid retrieval over profile_chunks combining pgvector cosine similarity
    (native SQL operator on PostgreSQL, Python cosine fallback on SQLite) with
    keyword overlap scoring.
    """
    query_embedding = await llm_gateway.embed_text(query_text)
    query_tokens = _tokenize(query_text)

    dialect_name = session.bind.dialect.name if session.bind is not None else "sqlite"

    stmt = select(ProfileChunk).where(ProfileChunk.profile_id == profile_id)
    if chunk_types:
        stmt = stmt.where(ProfileChunk.chunk_type.in_(list(chunk_types)))

    if dialect_name == "postgresql":
        # Fetch top 3x candidates ordered by pgvector cosine distance then re-rank with hybrid keyword score
        vec_literal = "[" + ",".join(f"{x:.6f}" for x in query_embedding) + "]"
        stmt = stmt.order_by(
            text(f"embedding <=> '{vec_literal}'::vector")
        ).limit(max(top_k * 3, 24))

    result = await session.execute(stmt)
    candidates = list(result.scalars().all())

    scored: List[RetrievedChunk] = []
    for chunk in candidates:
        vec_sim = cosine_similarity(query_embedding, chunk.embedding)
        kw_sim = _keyword_overlap_score(query_tokens, f"{chunk.title} {chunk.content}")
        hybrid = round((0.65 * vec_sim) + (0.35 * kw_sim), 4)
        scored.append(
            RetrievedChunk(
                chunk=chunk,
                vector_score=round(vec_sim, 4),
                keyword_score=round(kw_sim, 4),
                hybrid_score=hybrid,
            )
        )

    scored.sort(key=lambda item: item.hybrid_score, reverse=True)
    return scored[:top_k]
