from __future__ import annotations

import asyncio
import logging
import threading

from app.db.models import EMBEDDING_DIM

logger = logging.getLogger(__name__)


class EmbeddingError(Exception):
    """Raised when the embedding model cannot be loaded or returns unexpected shapes."""


class Embedder:
    """Local text embeddings via fastembed (ONNX), off the event loop."""

    def __init__(self, model_name: str) -> None:
        self._model_name = model_name
        self._model = None
        self._load_lock = threading.Lock()
        # e5-family models expect task prefixes and lose quality without them.
        self._needs_prefix = "e5" in model_name.lower()

    @property
    def model_name(self) -> str:
        return self._model_name

    def _get_model(self):
        if self._model is None:
            with self._load_lock:
                if self._model is None:
                    try:
                        from fastembed import TextEmbedding
                    except ImportError as exc:
                        raise EmbeddingError("fastembed no está instalado.") from exc
                    logger.info("Loading embedding model %s", self._model_name)
                    self._model = TextEmbedding(model_name=self._model_name)
                    logger.info("Embedding model %s loaded", self._model_name)
        return self._model

    @staticmethod
    def _check_dim(vector: list[float]) -> list[float]:
        if len(vector) != EMBEDDING_DIM:
            raise EmbeddingError(
                f"El modelo de embeddings devolvió vectores de {len(vector)} dimensiones, "
                f"pero la base espera {EMBEDDING_DIM}. Cambia EMBEDDING_MODEL o migra la columna."
            )
        return vector

    def _embed_documents_sync(self, texts: list[str]) -> list[list[float]]:
        model = self._get_model()
        prepared = [f"passage: {text}" for text in texts] if self._needs_prefix else texts
        return [self._check_dim(vec.tolist()) for vec in model.embed(prepared)]

    def _embed_query_sync(self, text: str) -> list[float]:
        model = self._get_model()
        prepared = f"query: {text}" if self._needs_prefix else text
        vector = next(iter(model.query_embed([prepared])))
        return self._check_dim(vector.tolist())

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return await asyncio.to_thread(self._embed_documents_sync, texts)

    async def embed_query(self, text: str) -> list[float]:
        return await asyncio.to_thread(self._embed_query_sync, text)

    async def warmup(self) -> None:
        """Load the model eagerly so the first user request does not pay for it."""
        await asyncio.to_thread(self._get_model)
