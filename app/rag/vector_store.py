from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories import ChunkRepository
from app.rag.embeddings import Embedder
from app.rag.loaders import DocumentError
from app.rag.splitter import estimate_tokens, split_text

logger = logging.getLogger(__name__)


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
        vector = await self._embedder.embed_query(query)
        matches = await ChunkRepository(session).search(
            user_id=user_id, embedding=vector, limit=limit, min_score=min_score
        )
        return [
            RetrievedChunk(
                content=match.content,
                filename=match.filename,
                score=match.score,
                chunk_index=match.chunk_index,
            )
            for match in matches
        ]
