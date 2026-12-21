from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories import ChunkMatch, ChunkRepository
from app.rag.embeddings import Embedder, EmbeddingError
from app.rag.loaders import DocumentError
from app.rag.splitter import estimate_tokens, split_text

logger = logging.getLogger(__name__)

_VECTOR_WEIGHT = 0.6
_KEYWORD_WEIGHT = 0.4
_KEYWORD_MIN_SCORE = 0.2


@dataclass(frozen=True)
class RetrievedChunk:
    content: str
    filename: str
    score: float
    chunk_index: int


class RagService:
    """Indexes documents and searches them, always scoped to one user."""

    def __init__(
        self,
        embedder: Embedder,
        *,
        chunk_size: int = 1000,
        chunk_overlap: int = 150,
    ) -> None:
        self._embedder = embedder
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap

    async def index_document(
        self,
        session: AsyncSession,
        *,
        document_id: int,
        user_id: int,
        text: str,
    ) -> int:
        chunks = split_text(
            text,
            chunk_size=self._chunk_size,
            chunk_overlap=self._chunk_overlap,
        )
        vectors = await self._embedder.embed_documents(chunks)
        if len(vectors) != len(chunks):
            raise DocumentError("El servicio de embeddings devolvió un resultado inconsistente.")
        rows = [
            (index, chunk, estimate_tokens(chunk), vector)
            for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
        ]
        repo = ChunkRepository(session)
        count = await repo.replace_for_document(
            document_id=document_id, user_id=user_id, chunks=rows
        )
        logger.info("Indexed document %s: %s chunks", document_id, count)
        return count

    async def search(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        query: str,
        limit: int = 5,
        min_score: float = 0.25,
    ) -> list[RetrievedChunk]:
        """Hybrid search: fuse vector similarity and trigram keyword matches."""
        repo = ChunkRepository(session)
        candidate_limit = max(limit * 2, limit)
        vector_matches: list[ChunkMatch] = []
        try:
            vector = await self._embedder.embed_query(query)
        except EmbeddingError as exc:
            logger.warning("Query embedding failed, using keyword search only: %s", exc)
        else:
            vector_matches = await repo.search(
                user_id=user_id,
                embedding=vector,
                limit=candidate_limit,
                min_score=min_score,
            )
        keyword_matches = await repo.search_keyword(
            user_id=user_id,
            query=query,
            limit=candidate_limit,
            min_score=min(min_score, _KEYWORD_MIN_SCORE),
        )

        matches_by_key: dict[tuple[int, int], ChunkMatch] = {}
        weighted_scores: dict[tuple[int, int], float] = {}
        weights: dict[tuple[int, int], float] = {}

        def _add(modality_matches: list[ChunkMatch], weight: float) -> None:
            for match in modality_matches:
                key = (match.document_id, match.chunk_index)
                matches_by_key.setdefault(key, match)
                weighted_scores[key] = weighted_scores.get(key, 0.0) + match.score * weight
                weights[key] = weights.get(key, 0.0) + weight

        _add(vector_matches, _VECTOR_WEIGHT)
        _add(keyword_matches, _KEYWORD_WEIGHT)

        ranked = sorted(
            (
                RetrievedChunk(
                    content=match.content,
                    filename=match.filename,
                    score=weighted_scores[key] / weights[key],
                    chunk_index=match.chunk_index,
                )
                for key, match in matches_by_key.items()
            ),
            key=lambda chunk: chunk.score,
            reverse=True,
        )
        return ranked[:limit]
