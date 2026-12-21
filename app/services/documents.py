from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from app.db.models import DocumentStatus
from app.db.repositories import DocumentRepository
from app.db.session import Database
from app.rag.embeddings import EmbeddingError
from app.rag.loaders import DocumentError, extract_text
from app.rag.vector_store import RagService
from app.telegram.texts import normalize_language, t

logger = logging.getLogger(__name__)


async def index_document_job(
    *,
    bot: Bot,
    db: Database,
    rag: RagService,
    document_id: int,
    user_id: int,
    chat_id: int,
    filename: str,
    data: bytes,
    language: str,
) -> None:
    """Extract, chunk, embed and store a document; notify the user when done."""
    lang = normalize_language(language)
    try:
        async with db.session() as session:
            await DocumentRepository(session).set_status(
                document_id, DocumentStatus.INDEXING.value
            )
        text = await asyncio.to_thread(extract_text, filename, data)
        async with db.session() as session:
            chunks = await rag.index_document(
                session, document_id=document_id, user_id=user_id, text=text
            )
            await DocumentRepository(session).set_status(
                document_id,
                DocumentStatus.READY.value,
                chunks_count=chunks,
            )
        await _safe_send(
            bot, chat_id, t(lang, "docs_indexed", filename=filename, chunks=chunks)
        )
    except (DocumentError, EmbeddingError) as exc:
        await _mark_failed(
            db=db, bot=bot, chat_id=chat_id, language=lang,
            document_id=document_id, filename=filename, reason=str(exc),
        )
    except Exception:  # noqa: BLE001 - background job must report any failure
        logger.exception("Unexpected error indexing document %s", document_id)
        await _mark_failed(
            db=db, bot=bot, chat_id=chat_id, language=lang,
            document_id=document_id, filename=filename,
            reason="Error interno al indexar el documento.",
        )


async def _mark_failed(
    *,
    db: Database,
    bot: Bot,
    chat_id: int,
    language: str,
    document_id: int,
    filename: str,
    reason: str,
) -> None:
    try:
        async with db.session() as session:
            await DocumentRepository(session).set_status(
                document_id,
                DocumentStatus.FAILED.value,
                error=reason[:500],
                chunks_count=0,
            )
    except Exception:  # noqa: BLE001
        logger.exception("Could not mark document %s as failed", document_id)
    await _safe_send(
        bot, chat_id, t(language, "docs_failed", filename=filename, error=reason)
    )


async def _safe_send(bot: Bot, chat_id: int, text: str) -> None:
    try:
        await bot.send_message(chat_id, text)
    except TelegramAPIError as exc:
        logger.info("Could not notify chat %s: %s", chat_id, exc)
